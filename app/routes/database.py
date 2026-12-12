"""管理员数据库管理 API：报价列表/新增/修改/删除、导出、备份与恢复。

整个 /api/database 路由只允许管理员访问。删除类操作先备份，备份失败则不删除。
"""
from __future__ import annotations

import os
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, StrictInt

from app.auth import require_admin
from app.config import BACKUP_DIR
from app.database import backup_database, connect, database_uid, restore_database
from app.services.excel_service import build_export
from app.services.pricing import normalize_quote

router = APIRouter(
    prefix='/api/database',
    tags=['数据库管理'],
    dependencies=[Depends(require_admin)],
)

QUOTE_SELECT = '''q.id, q.batch_id, q.product_code, q.product_name, q.market_price, q.discount,
    q.discount_factor, q.purchase_price, q.lead_time, q.quote_date, q.quote_time, q.salesperson,
    q.raw_quote, q.recommended_discount_factor, q.recommended_discount, q.recommended_price,
    q.source_type, q.source_key, q.uploaded_by,
    to_char(q.uploaded_at, 'YYYY-MM-DD HH24:MI:SS') AS uploaded_at,
    to_char(q.created_at, 'YYYY-MM-DD HH24:MI:SS') AS created_at,
    b.filename AS batch_filename'''


class QuoteData(BaseModel):
    product_code: str
    product_name: str = ''
    market_price: str = ''
    purchase_price: str = ''
    discount: str = ''
    discount_factor: Optional[float] = None
    lead_time: str = ''
    salesperson: str = ''
    quote_date: str = ''
    quote_time: str = ''
    raw_quote: str = ''
    batch_id: Optional[int] = None
    source_type: str = 'manual'


@router.get('/quotes')
def list_quotes(q: str = '', source: str = '', batch_id: Optional[int] = None, limit: int = 200, offset: int = 0):
    where = ' WHERE 1=1'
    args = []
    if q:
        like = f'%{q}%'
        where += (' AND (q.product_code ILIKE ? OR q.product_name ILIKE ? OR q.salesperson ILIKE ?'
                  ' OR q.uploaded_by ILIKE ? OR b.filename ILIKE ?)')
        args += [like, like, like, like, like]
    if source:
        where += ' AND q.source_type=?'
        args.append(source)
    if batch_id is not None:
        where += ' AND q.batch_id=?'
        args.append(batch_id)
    page_size = max(1, min(limit, 10000))
    page_offset = max(0, offset)
    with connect() as db:
        total = db.execute(
            'SELECT COUNT(*) AS total FROM quotes q LEFT JOIN batches b ON b.id=q.batch_id' + where,
            args,
        ).fetchone()['total']
        rows = db.execute(
            'SELECT ' + QUOTE_SELECT + ' FROM quotes q LEFT JOIN batches b ON b.id=q.batch_id' + where
            + ' ORDER BY q.id DESC LIMIT ? OFFSET ?',
            args + [page_size, page_offset],
        ).fetchall()
        return {'items': [dict(x) for x in rows], 'total': total, 'shown': len(rows)}


@router.post('/quotes')
def add_quote(data: QuoteData, admin: dict = Depends(require_admin)):
    d = normalize_quote(data.model_dump())
    if d['source_type'] == 'excel' and d.get('batch_id') is None:
        raise HTTPException(400, 'Excel 来源必须指定批次')
    with connect() as db:
        row = db.execute(
            '''INSERT INTO quotes(batch_id,product_code,product_name,market_price,discount,discount_factor,purchase_price,
                recommended_discount_factor,recommended_discount,recommended_price,lead_time,quote_date,quote_time,salesperson,
                raw_quote,source_type,uploaded_by,uploaded_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,now()) RETURNING id''',
            (d.get('batch_id'), d['product_code'], d['product_name'], d['market_price'], d['discount'], d['discount_factor'],
             d['purchase_price'], d['recommended_discount_factor'], d['recommended_discount'], d['recommended_price'],
             d['lead_time'], d['quote_date'], d['quote_time'], d['salesperson'], d['raw_quote'], d['source_type'],
             admin['username']),
        ).fetchone()
        return {'ok': True, 'id': row['id']}


@router.put('/quotes/{quote_id}')
def update_quote(quote_id: int, data: QuoteData):
    """编辑报价字段；不修改上传人/上传时间。"""
    d = normalize_quote(data.model_dump())
    with connect() as db:
        cur = db.execute(
            '''UPDATE quotes SET product_code=?,product_name=?,market_price=?,purchase_price=?,discount=?,discount_factor=?,
                recommended_discount_factor=?,recommended_discount=?,recommended_price=?,lead_time=?,salesperson=?,quote_date=?,
                quote_time=?,raw_quote=? WHERE id=?''',
            (d['product_code'], d['product_name'], d['market_price'], d['purchase_price'], d['discount'], d['discount_factor'],
             d['recommended_discount_factor'], d['recommended_discount'], d['recommended_price'], d['lead_time'],
             d['salesperson'], d['quote_date'], d['quote_time'], d['raw_quote'], quote_id),
        )
        if not cur.rowcount:
            raise HTTPException(404, '记录不存在')
    return {'ok': True}


@router.delete('/quotes/batch/{batch_id}')
def delete_batch_quotes(batch_id: int):
    """按批次永久删除该批次的报价记录，保留批次来源元数据。"""
    with connect() as db:
        batch = db.execute('SELECT id, filename FROM batches WHERE id=?', (batch_id,)).fetchone()
    if not batch:
        raise HTTPException(404, '批次不存在')
    try:
        backup = backup_database('before_batch_quotes_delete')
    except Exception as exc:
        raise HTTPException(500, f'备份失败，未删除：{exc}')
    with connect() as db:
        cur = db.execute('DELETE FROM quotes WHERE batch_id=?', (batch_id,))
        db.execute(
            'UPDATE batches SET row_count=0, data_purged_at=now() WHERE id=?',
            (batch_id,),
        )
        deleted = cur.rowcount
    return {'ok': True, 'deleted': deleted, 'batch_id': batch_id,
            'filename': batch['filename'], 'backup': backup}


@router.delete('/quotes/all')
def delete_all_quotes():
    """永久删除所有报价记录；先备份，批次来源元数据保留。"""
    try:
        backup = backup_database('before_all_quotes_delete')
    except Exception as exc:
        raise HTTPException(500, f'备份失败，未删除：{exc}')
    with connect() as db:
        cur = db.execute('DELETE FROM quotes')
        db.execute('UPDATE batches SET row_count=0, data_purged_at=now()')
        deleted = cur.rowcount
    return {'ok': True, 'deleted': deleted, 'backup': backup}


@router.delete('/quotes/{quote_id}')
def remove_quote(quote_id: int):
    try:
        backup = backup_database('before_quote_delete')
    except Exception as exc:
        raise HTTPException(500, f'备份失败，未删除：{exc}')
    with connect() as db:
        cur = db.execute('DELETE FROM quotes WHERE id=?', (quote_id,))
        if not cur.rowcount:
            raise HTTPException(404, '记录不存在')
    return {'ok': True, 'backup': backup}


class BulkDelete(BaseModel):
    ids: List[StrictInt]


@router.post('/quotes/bulk-delete')
def bulk_delete(data: BulkDelete):
    """按明确记录 ID 批量删除；先备份，再验证完整性，避免部分删除。"""
    ids = data.ids
    if not ids:
        raise HTTPException(400, '请先选择记录')
    if len(ids) > 10000:
        raise HTTPException(400, '单次最多删除 10000 条记录')
    if any(isinstance(value, bool) or value <= 0 for value in ids):
        raise HTTPException(400, '记录 ID 必须为正整数')
    if len(ids) != len(set(ids)):
        raise HTTPException(400, '选择列表中存在重复记录')

    # 备份失败时绝不执行删除。
    try:
        backup = backup_database('before_bulk_delete')
    except Exception as exc:
        raise HTTPException(500, f'备份失败，已阻止删除：{exc}')

    placeholders = ','.join('?' for _ in ids)
    with connect() as db:
        existing = {
            row['id'] for row in db.execute(
                f'SELECT id FROM quotes WHERE id IN ({placeholders})', ids
            ).fetchall()
        }
        missing = sorted(set(ids) - existing)
        if missing:
            raise HTTPException(404, f'部分记录不存在，整批未删除：{missing[:20]}')
        cursor = db.execute(
            f'DELETE FROM quotes WHERE id IN ({placeholders})', ids
        )
        if cursor.rowcount != len(ids):
            raise HTTPException(409, '实际删除数量与选择数量不一致')

    return {'ok': True, 'deleted': cursor.rowcount, 'backup': backup}


@router.get('/export')
def export(scope: str = 'all', q: str = '', source: str = '', batch_id: Optional[int] = None, ids: str = ''):
    sql = 'SELECT ' + QUOTE_SELECT + ' FROM quotes q LEFT JOIN batches b ON b.id=q.batch_id WHERE 1=1'
    args = []
    scope_name = {
        'all': '全部有效数据', 'filtered': '当前搜索/筛选结果',
        'batch': '指定 Excel 上传批次', 'selected': '手动勾选记录',
    }.get(scope)
    if not scope_name:
        raise HTTPException(400, '未知导出范围')
    if scope == 'filtered':
        if q:
            like = f'%{q}%'
            sql += (' AND (q.product_code ILIKE ? OR q.product_name ILIKE ? OR q.salesperson ILIKE ?'
                    ' OR q.uploaded_by ILIKE ? OR b.filename ILIKE ?)')
            args += [like, like, like, like, like]
        if source:
            sql += ' AND q.source_type=?'
            args.append(source)
    elif scope == 'batch':
        if batch_id is None:
            raise HTTPException(400, '请指定批次')
        sql += ' AND q.batch_id=?'
        args.append(batch_id)
    elif scope == 'selected':
        selected = [int(x) for x in ids.split(',') if x.strip().isdigit()]
        if not selected:
            raise HTTPException(400, '请选择要导出的记录')
        sql += f" AND q.id IN ({','.join('?' for _ in selected)})"
        args += selected
    sql += ' ORDER BY q.id DESC'
    with connect() as db:
        rows = [dict(r) for r in db.execute(sql, args).fetchall()]
    content = build_export(rows, scope_name, database_uid())
    return StreamingResponse(
        BytesIO(content),
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': 'attachment; filename="quote_database_export.xlsx"'},
    )


@router.get('/template')
def template():
    from app.services.excel_service import template_bytes
    return StreamingResponse(
        BytesIO(template_bytes()),
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': 'attachment; filename="quote_import_template.xlsx"'},
    )


@router.post('/backup')
def backup():
    try:
        return {'ok': True, 'path': backup_database('manual')}
    except Exception as exc:
        raise HTTPException(500, str(exc))


@router.get('/backups')
def list_backups():
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(BACKUP_DIR.glob('*.dump'), key=lambda p: p.stat().st_mtime, reverse=True)
    return [
        {
            'name': p.name,
            'size': p.stat().st_size,
            'modified_at': datetime.fromtimestamp(p.stat().st_mtime).strftime('%Y-%m-%d %H:%M:%S'),
        }
        for p in files
    ]


@router.delete('/backups/{filename}')
def delete_backup(filename: str):
    """删除备份目录内的指定备份；不触碰当前数据库和用户报价。"""
    if filename != os.path.basename(filename) or not filename.endswith('.dump'):
        raise HTTPException(400, '备份文件名无效')
    target = BACKUP_DIR / filename
    if not target.is_file():
        raise HTTPException(404, '备份文件不存在')
    try:
        target.unlink()
    except OSError as exc:
        raise HTTPException(500, f'删除备份失败：{exc}')
    return {'ok': True, 'deleted': filename}


@router.post('/restore/{filename}')
def restore_backup(filename: str):
    # 只允许恢复备份目录内的 .dump 文件，禁止路径穿越或任意文件读取。
    if filename != Path(filename).name or not filename.endswith('.dump'):
        raise HTTPException(400, '备份文件名无效')
    if not (BACKUP_DIR / filename).is_file():
        raise HTTPException(404, '备份文件不存在')
    try:
        safety = restore_database(filename)
        return {'ok': True, 'restored_from': filename, 'safety_backup': safety}
    except Exception as exc:
        raise HTTPException(500, f'恢复失败：{exc}')
