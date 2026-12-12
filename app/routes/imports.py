"""Excel 上传批次管理。

权限规则：
- 任意已登录普通用户可上传；批次记录上传人 uploaded_by 与上传时间 uploaded_at。
- 普通用户可看到所有批次，但只能隐藏/删除自己上传批次的数据；
- 管理员可管理全部批次（包括已隐藏来源）。
- 所有删除数据类型操作先备份，备份失败则阻止删除。
"""
from __future__ import annotations

import hashlib

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from io import BytesIO

from app.auth import require_admin, require_user_or_admin
from app.config import MAX_UPLOAD_MB
from app.database import backup_database, connect
from app.services.excel_service import parse_excel, template_bytes

router = APIRouter(prefix='/api/batches', tags=['批次管理'])


def _insert_quote(db, batch_id, row, uploaded_by, uploaded_at):
    r = dict(row)
    db.execute(
        '''INSERT INTO quotes(batch_id,product_code,product_name,market_price,discount,discount_factor,purchase_price,
            recommended_discount_factor,recommended_discount,recommended_price,lead_time,quote_date,quote_time,salesperson,raw_quote,
            source_type,source_key,uploaded_by,uploaded_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
        (batch_id, r.get('product_code', ''), r.get('product_name', ''), r.get('market_price', ''), r.get('discount', ''),
         r.get('discount_factor'), r.get('purchase_price', ''), r.get('recommended_discount_factor'),
         r.get('recommended_discount', ''), r.get('recommended_price', ''), r.get('lead_time', ''), r.get('quote_date', ''),
         r.get('quote_time', ''), r.get('salesperson', ''), r.get('raw_quote', ''), 'excel', r.get('source_key', ''),
         uploaded_by, uploaded_at),
    )


async def _handle_upload(file: UploadFile, actor: dict) -> dict:
    content = await file.read()
    if len(content) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f'文件超过{MAX_UPLOAD_MB}MB限制')
    digest = hashlib.sha256(content).hexdigest()
    try:
        rows = parse_excel(content)
    except Exception as exc:
        raise HTTPException(400, str(exc))
    if not rows:
        raise HTTPException(400, 'Excel 没有可导入的报价数据')
    with connect() as db:
        # 锁住同哈希批次：有数据才视为重复；已隐藏/已清空的旧批次允许复用重新导入。
        old = db.execute(
            'SELECT id, row_count, (SELECT COUNT(*) FROM quotes q WHERE q.batch_id=batches.id) AS actual_count '
            'FROM batches WHERE file_hash=? FOR UPDATE',
            (digest,),
        ).fetchone()
        if old and old['actual_count'] > 0:
            return {'duplicate': True, 'batch_id': old['id'], 'inserted': 0}
        if old:
            batch = db.execute(
                'UPDATE batches SET filename=?, row_count=?, upload_visible=1, uploaded_by=?, '
                'uploaded_at=now(), data_purged_at=NULL, deleted_at=NULL, active=1 '
                'WHERE id=? RETURNING id, uploaded_at',
                (file.filename or '未命名.xlsx', len(rows), actor['username'], old['id']),
            ).fetchone()
        else:
            # 唯一索引兜底并发上传同一文件：冲突时不插入，返回已有批次。
            batch = db.execute(
                'INSERT INTO batches(filename,file_hash,row_count,upload_visible,uploaded_by) '
                'VALUES(?,?,?,1,?) ON CONFLICT (file_hash) DO NOTHING RETURNING id, uploaded_at',
                (file.filename or '未命名.xlsx', digest, len(rows), actor['username']),
            ).fetchone()
        if not batch:
            old = db.execute('SELECT id FROM batches WHERE file_hash=?', (digest,)).fetchone()
            return {'duplicate': True, 'batch_id': old['id'] if old else None, 'inserted': 0}
        batch_id = batch['id']
        uploaded_at = batch['uploaded_at']
        inserted = 0
        uuid_row = db.execute("SELECT value FROM app_meta WHERE key='database_uuid'").fetchone()
        db_uuid = uuid_row['value'] if uuid_row else ''
        for row in rows:
            source_key = row.get('source_key', '')
            duplicate = False
            if source_key:
                # 同一数据库导出的记录：若原始报价 ID 仍存在，则跳过；跨库导入则按 source_key 去重。
                parts = source_key.split(':')
                if len(parts) >= 3 and parts[-2] == 'quote' and parts[0] == db_uuid:
                    try:
                        duplicate = db.execute('SELECT 1 AS found FROM quotes WHERE id=?', (int(parts[-1]),)).fetchone() is not None
                    except ValueError:
                        duplicate = False
                else:
                    duplicate = db.execute('SELECT 1 AS found FROM quotes WHERE source_key=?', (source_key,)).fetchone() is not None
            if duplicate:
                continue
            _insert_quote(db, batch_id, row, actor['username'], uploaded_at)
            inserted += 1
        db.execute('UPDATE batches SET row_count=? WHERE id=?', (inserted, batch_id))
        skipped = len(rows) - inserted
        if rows and inserted == 0:
            db.execute('DELETE FROM batches WHERE id=?', (batch_id,))
            return {'batch_id': None, 'inserted': 0, 'duplicate': True, 'skipped_duplicates': skipped}
    return {'batch_id': batch_id, 'inserted': inserted, 'duplicate': False, 'skipped_duplicates': skipped}


@router.post('')
async def upload(file: UploadFile = File(...), actor: dict = Depends(require_user_or_admin)):
    return await _handle_upload(file, actor)


def _batch_select(where: str) -> str:
    return f'''SELECT b.id, b.filename, b.file_hash, b.row_count, b.active, b.upload_visible,
                 b.uploaded_by,
                 to_char(b.uploaded_at, 'YYYY-MM-DD HH24:MI:SS') AS uploaded_at,
                 to_char(b.deleted_at, 'YYYY-MM-DD HH24:MI:SS') AS deleted_at,
                 to_char(b.data_purged_at, 'YYYY-MM-DD HH24:MI:SS') AS data_purged_at,
                 (SELECT COUNT(*) FROM quotes q WHERE q.batch_id=b.id) AS actual_count
          FROM batches b {where} ORDER BY b.id DESC'''


def _decorate(rows, actor):
    result = []
    for row in rows:
        item = dict(row)
        item['is_owner'] = item.get('uploaded_by') == actor['username']
        item['can_delete'] = actor['role'] == 'admin' or item['is_owner']
        result.append(item)
    return result


@router.get('')
def list_batches(actor: dict = Depends(require_user_or_admin)):
    with connect() as db:
        rows = db.execute(_batch_select('WHERE b.upload_visible=1')).fetchall()
        return _decorate(rows, actor)


@router.get('/all-sources')
def all_sources(admin: dict = Depends(require_admin)):
    with connect() as db:
        rows = db.execute(_batch_select('')).fetchall()
        return [dict(x) for x in rows]


@router.get('/template')
def download_template(actor: dict = Depends(require_user_or_admin)):
    return StreamingResponse(
        BytesIO(template_bytes()),
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': 'attachment; filename="quote_import_template.xlsx"'},
    )


@router.get('/{batch_id}/quotes')
def batch_quotes(batch_id: int, actor: dict = Depends(require_user_or_admin)):
    with connect() as db:
        rows = db.execute('SELECT * FROM quotes WHERE batch_id=? ORDER BY id DESC', (batch_id,)).fetchall()
        return [dict(x) for x in rows]


def _owned_batch(db, batch_id: int, actor: dict) -> dict:
    batch = db.execute(
        'SELECT id, filename, uploaded_by FROM batches WHERE id=?', (batch_id,)
    ).fetchone()
    if not batch:
        raise HTTPException(404, '上传记录不存在')
    if actor['role'] != 'admin' and batch['uploaded_by'] != actor['username']:
        raise HTTPException(403, '只能删除自己上传批次的数据')
    return batch


@router.delete('/{batch_id}')
def hide_batch(batch_id: int, actor: dict = Depends(require_user_or_admin)):
    """Excel 上传管理删除仅隐藏来源记录，不删除报价数据；删除前仍自动备份。"""
    with connect() as db:
        _owned_batch(db, batch_id, actor)
    try:
        backup = backup_database('before_batch_hide')
    except Exception as exc:
        raise HTTPException(500, f'自动备份失败，已阻止删除：{exc}')
    with connect() as db:
        db.execute('UPDATE batches SET upload_visible=0 WHERE id=?', (batch_id,))
    return {'ok': True, 'hidden': True, 'backup': backup, 'message': '上传记录已隐藏，报价数据保留'}


@router.post('/{batch_id}/restore')
def restore_batch(batch_id: int, admin: dict = Depends(require_admin)):
    with connect() as db:
        cur = db.execute('UPDATE batches SET upload_visible=1 WHERE id=?', (batch_id,))
        if not cur.rowcount:
            raise HTTPException(404, '来源记录不存在')
    return {'ok': True}


@router.delete('/{batch_id}/data')
def purge_batch_data(batch_id: int, actor: dict = Depends(require_user_or_admin)):
    """永久删除批次报价：先校验归属，再备份，最后删除；来源元数据保留。"""
    with connect() as db:
        batch = _owned_batch(db, batch_id, actor)
    try:
        backup = backup_database('before_batch_purge')
    except Exception as exc:
        raise HTTPException(500, f'自动备份失败，已阻止删除：{exc}')
    with connect() as db:
        cur = db.execute('DELETE FROM quotes WHERE batch_id=?', (batch_id,))
        count = cur.rowcount
        db.execute("UPDATE batches SET data_purged_at=now(), row_count=0 WHERE id=?", (batch_id,))
    return {'ok': True, 'deleted_quotes': count, 'backup': backup, 'filename': batch['filename']}


@router.put('/{batch_id}/replace')
async def replace_batch(batch_id: int, file: UploadFile = File(...), actor: dict = Depends(require_user_or_admin)):
    """兼容旧入口，但不覆盖旧批次；新文件按独立批次上传。"""
    return await _handle_upload(file, actor)
