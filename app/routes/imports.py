import hashlib
from fastapi import APIRouter, UploadFile, File, HTTPException
from app.database import connect, backup_database
from app.services.excel_service import parse_excel

router = APIRouter(prefix='/api/batches', tags=['批次管理'])

def _insert_quote(db, batch_id, row):
    r=dict(row); r['source_type']='excel'
    db.execute('''INSERT INTO quotes(batch_id,product_code,product_name,market_price,discount,discount_factor,purchase_price,
        recommended_discount_factor,recommended_discount,recommended_price,lead_time,quote_date,quote_time,salesperson,raw_quote,source_type,source_key)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
        (batch_id,r.get('product_code',''),r.get('product_name',''),r.get('market_price',''),r.get('discount',''),r.get('discount_factor'),
         r.get('purchase_price',''),r.get('recommended_discount_factor'),r.get('recommended_discount',''),r.get('recommended_price',''),
         r.get('lead_time',''),r.get('quote_date',''),r.get('quote_time',''),r.get('salesperson',''),r.get('raw_quote',''),'excel',r.get('source_key','')))

@router.post('')
async def upload(file: UploadFile = File(...)):
    content=await file.read()
    if len(content)>30*1024*1024: raise HTTPException(413,'文件超过30MB限制')
    digest=hashlib.sha256(content).hexdigest()
    try: rows=parse_excel(content)
    except Exception as e: raise HTTPException(400,str(e))
    with connect() as db:
        old=db.execute('SELECT id FROM batches WHERE file_hash=?',(digest,)).fetchone()
        if old: return {'duplicate':True,'batch_id':old['id'],'inserted':0}
        cur=db.execute('INSERT INTO batches(filename,file_hash,row_count,upload_visible) VALUES(?,?,?,1)',(file.filename,digest,len(rows)))
        batch_id=cur.lastrowid
        inserted=0
        for row in rows:
            source_key=row.get('source_key','')
            duplicate=False
            if source_key:
                # 同一数据库导出的记录：若原始报价 ID 仍存在，则跳过；跨库导入则按 source_key 去重。
                parts=source_key.split(':')
                if len(parts)>=3 and parts[-2]=='quote' and parts[0]==db.execute("SELECT value FROM app_meta WHERE key='database_uuid'").fetchone()[0]:
                    try: duplicate=db.execute('SELECT 1 FROM quotes WHERE id=?',(int(parts[-1]),)).fetchone() is not None
                    except ValueError: duplicate=False
                else:
                    duplicate=db.execute('SELECT 1 FROM quotes WHERE source_key=?',(source_key,)).fetchone() is not None
            if duplicate: continue
            _insert_quote(db,batch_id,row); inserted+=1
        db.execute('UPDATE batches SET row_count=? WHERE id=?',(inserted,batch_id))
        skipped=len(rows)-inserted
        if rows and inserted==0:
            db.execute('DELETE FROM batches WHERE id=?',(batch_id,))
            return {'batch_id':None,'inserted':0,'duplicate':True,'skipped_duplicates':skipped}
    return {'batch_id':batch_id,'inserted':inserted,'duplicate':False,'skipped_duplicates':len(rows)-inserted}

@router.get('')
def list_batches():
    with connect() as db:
        rows=db.execute('''SELECT b.*, (SELECT COUNT(*) FROM quotes q WHERE q.batch_id=b.id) AS actual_count
          FROM batches b WHERE b.upload_visible=1 ORDER BY b.id DESC''').fetchall()
        return [dict(x) for x in rows]

@router.get('/all-sources')
def all_sources():
    with connect() as db:
        rows=db.execute('''SELECT b.*, (SELECT COUNT(*) FROM quotes q WHERE q.batch_id=b.id) AS actual_count
          FROM batches b ORDER BY b.id DESC''').fetchall()
        return [dict(x) for x in rows]

@router.get('/{batch_id}/quotes')
def batch_quotes(batch_id:int):
    with connect() as db:
        rows=db.execute('SELECT * FROM quotes WHERE batch_id=? ORDER BY id DESC',(batch_id,)).fetchall()
        return [dict(x) for x in rows]

@router.delete('/{batch_id}')
def hide_batch(batch_id:int):
    """Excel 上传管理删除仅隐藏来源记录，不删除报价数据。"""
    with connect() as db:
        cur=db.execute('UPDATE batches SET upload_visible=0 WHERE id=?',(batch_id,))
        if not cur.rowcount: raise HTTPException(404,'上传记录不存在')
    return {'ok':True,'hidden':True,'message':'上传记录已隐藏，报价数据保留'}

@router.post('/{batch_id}/restore')
def restore_batch(batch_id:int):
    with connect() as db:
        cur=db.execute('UPDATE batches SET upload_visible=1 WHERE id=?',(batch_id,))
        if not cur.rowcount: raise HTTPException(404,'来源记录不存在')
    return {'ok':True}

@router.delete('/{batch_id}/data')
def purge_batch_data(batch_id:int):
    """数据库管理内永久删除批次报价：备份成功后再删除，保留来源元数据。"""
    try: backup=backup_database('before_batch_purge')
    except Exception as e: raise HTTPException(500,f'自动备份失败，已阻止删除：{e}')
    with connect() as db:
        batch=db.execute('SELECT id,filename FROM batches WHERE id=?',(batch_id,)).fetchone()
        if not batch: raise HTTPException(404,'来源批次不存在')
        cur=db.execute('DELETE FROM quotes WHERE batch_id=?',(batch_id,))
        count=cur.rowcount
        db.execute("UPDATE batches SET data_purged_at=datetime('now','localtime'),row_count=0 WHERE id=?",(batch_id,))
    return {'ok':True,'deleted_quotes':count,'backup':backup,'filename':batch['filename']}

@router.put('/{batch_id}/replace')
async def replace_batch(batch_id:int, file:UploadFile=File(...)):
    """兼容旧入口，但不覆盖旧批次；新文件按独立批次上传。"""
    return await upload(file)
