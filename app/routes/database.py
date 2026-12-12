from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, StrictInt
from typing import Optional, List
from app.database import connect, backup_database, database_uid, init_db
from app.config import BACKUP_DIR, DB_PATH
import sqlite3, os
from app.services.pricing import normalize_quote
from app.services.excel_service import build_export
from fastapi.responses import StreamingResponse
from io import BytesIO

router=APIRouter(prefix='/api/database',tags=['数据库管理'])

class QuoteData(BaseModel):
    product_code:str
    product_name:str=''
    market_price:str=''
    purchase_price:str=''
    discount:str=''
    discount_factor:Optional[float]=None
    lead_time:str=''
    salesperson:str=''
    quote_date:str=''
    quote_time:str=''
    raw_quote:str=''
    batch_id:Optional[int]=None
    source_type:str='manual'

@router.get('/quotes')
def list_quotes(q:str='',source:str='',batch_id:Optional[int]=None,limit:int=200,offset:int=0):
    where=' WHERE 1=1'; args=[]
    if q:
        like=f'%{q}%'; where+=' AND (q.product_code LIKE ? OR q.product_name LIKE ? OR q.salesperson LIKE ?)'; args += [like,like,like]
    if source: where+=' AND q.source_type=?'; args.append(source)
    if batch_id is not None: where+=' AND q.batch_id=?'; args.append(batch_id)
    page_size=max(1,min(limit,10000)); page_offset=max(0,offset)
    with connect() as db:
        total=db.execute('SELECT COUNT(*) FROM quotes q'+where,args).fetchone()[0]
        rows=db.execute(
            '''SELECT q.*,b.filename AS batch_filename FROM quotes q
               LEFT JOIN batches b ON b.id=q.batch_id'''+where+
            ' ORDER BY q.id DESC LIMIT ? OFFSET ?',
            args+[page_size,page_offset],
        ).fetchall()
        return {'items':[dict(x) for x in rows],'total':total,'shown':len(rows)}

@router.post('/quotes')
def add_quote(data:QuoteData):
    d=normalize_quote(data.model_dump())
    if d['source_type']=='excel' and d.get('batch_id') is None: raise HTTPException(400,'Excel 来源必须指定批次')
    with connect() as db:
        cur=db.execute('''INSERT INTO quotes(batch_id,product_code,product_name,market_price,discount,discount_factor,purchase_price,
            recommended_discount_factor,recommended_discount,recommended_price,lead_time,quote_date,quote_time,salesperson,raw_quote,source_type)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (d.get('batch_id'),d['product_code'],d['product_name'],d['market_price'],d['discount'],d['discount_factor'],d['purchase_price'],
             d['recommended_discount_factor'],d['recommended_discount'],d['recommended_price'],d['lead_time'],d['quote_date'],d['quote_time'],d['salesperson'],d['raw_quote'],d['source_type']))
        return {'ok':True,'id':cur.lastrowid}

@router.put('/quotes/{quote_id}')
def update_quote(quote_id:int,data:QuoteData):
    d=normalize_quote(data.model_dump())
    with connect() as db:
        cur=db.execute('''UPDATE quotes SET product_code=?,product_name=?,market_price=?,purchase_price=?,discount=?,discount_factor=?,
            recommended_discount_factor=?,recommended_discount=?,recommended_price=?,lead_time=?,salesperson=?,quote_date=?,quote_time=?,raw_quote=? WHERE id=?''',
            (d['product_code'],d['product_name'],d['market_price'],d['purchase_price'],d['discount'],d['discount_factor'],d['recommended_discount_factor'],
             d['recommended_discount'],d['recommended_price'],d['lead_time'],d['salesperson'],d['quote_date'],d['quote_time'],d['raw_quote'],quote_id))
        if not cur.rowcount: raise HTTPException(404,'记录不存在')
    return {'ok':True}

@router.delete('/quotes/{quote_id}')
def remove_quote(quote_id:int):
    try: backup=backup_database('before_quote_delete')
    except Exception as e: raise HTTPException(500,f'备份失败，未删除：{e}')
    with connect() as db:
        cur=db.execute('DELETE FROM quotes WHERE id=?',(quote_id,))
        if not cur.rowcount: raise HTTPException(404,'记录不存在')
    return {'ok':True,'backup':backup}

class BulkDelete(BaseModel):
    ids: List[StrictInt]


@router.post('/quotes/bulk-delete')
def bulk_delete(data: BulkDelete):
    """按明确记录 ID 批量删除；验证完整后再备份并执行，避免部分删除。"""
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
            row[0] for row in db.execute(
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
def export(scope:str='all',q:str='',source:str='',batch_id:Optional[int]=None,ids:str=''):
    sql='''SELECT q.* FROM quotes q LEFT JOIN batches b ON b.id=q.batch_id WHERE 1=1'''; args=[]
    scope_name={'all':'全部有效数据','filtered':'当前搜索/筛选结果','batch':'指定 Excel 上传批次','selected':'手动勾选记录'}.get(scope)
    if not scope_name: raise HTTPException(400,'未知导出范围')
    if scope=='filtered':
        if q:
            like=f'%{q}%';sql+=' AND (q.product_code LIKE ? OR q.product_name LIKE ? OR q.salesperson LIKE ?)';args += [like,like,like]
        if source:
            sql+=' AND q.source_type=?';args.append(source)
    elif scope=='batch':
        if batch_id is None: raise HTTPException(400,'请指定批次')
        sql+=' AND q.batch_id=?';args.append(batch_id)
    elif scope=='selected':
        selected=[int(x) for x in ids.split(',') if x.strip().isdigit()]
        if not selected: raise HTTPException(400,'请选择要导出的记录')
        sql+=f" AND q.id IN ({','.join('?' for _ in selected)})";args+=selected
    sql+=' ORDER BY q.id DESC'
    with connect() as db: rows=[dict(r) for r in db.execute(sql,args).fetchall()]
    content=build_export(rows,scope_name,database_uid())
    return StreamingResponse(BytesIO(content),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="quote_database_export.xlsx"'})

@router.get('/template')
def template():
    from app.services.excel_service import template_bytes
    return StreamingResponse(BytesIO(template_bytes()),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="quote_import_template.xlsx"'})

@router.post('/backup')
def backup():
    try: return {'ok':True,'path':backup_database('manual')}
    except Exception as e: raise HTTPException(500,str(e))


@router.get('/backups')
def list_backups():
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    files=sorted(BACKUP_DIR.glob('*.db'),key=lambda p:p.stat().st_mtime,reverse=True)
    return [{'name':p.name,'size':p.stat().st_size,'modified_at':__import__('datetime').datetime.fromtimestamp(p.stat().st_mtime).strftime('%Y-%m-%d %H:%M:%S')} for p in files]

@router.delete('/backups/{filename}')
def delete_backup(filename:str):
    """删除备份目录内的指定备份；不触碰当前数据库和用户报价。"""
    if filename != os.path.basename(filename) or not filename.endswith('.db'):
        raise HTTPException(400,'备份文件名无效')
    target=BACKUP_DIR / filename
    if not target.is_file(): raise HTTPException(404,'备份文件不存在')
    try:
        target.unlink()
    except OSError as e:
        raise HTTPException(500,f'删除备份失败：{e}')
    return {'ok':True,'deleted':filename}

@router.post('/restore/{filename}')
def restore_backup(filename:str):
    # 只允许恢复备份目录内的 .db 文件，禁止路径穿越或任意文件读取。
    if filename != os.path.basename(filename) or not filename.endswith('.db'):
        raise HTTPException(400,'备份文件名无效')
    source=BACKUP_DIR / filename
    if not source.is_file(): raise HTTPException(404,'备份文件不存在')
    try:
        safety=backup_database('before_restore')
        with connect() as current:
            current.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        src=sqlite3.connect(str(source))
        dst=sqlite3.connect(str(DB_PATH))
        try:
            check=src.execute('PRAGMA integrity_check').fetchone()[0]
            if check!='ok': raise RuntimeError(f'备份文件完整性检查失败：{check}')
            src.backup(dst)
            result=dst.execute('PRAGMA integrity_check').fetchone()[0]
            if result!='ok': raise RuntimeError(f'恢复后数据库检查失败：{result}')
        finally:
            dst.close();src.close()
        # 旧版本备份可能缺少新字段；恢复后立即执行兼容迁移，保证当前程序可继续工作。
        init_db()
        return {'ok':True,'restored_from':filename,'safety_backup':safety}
    except Exception as e:
        raise HTTPException(500,f'恢复失败：{e}')
