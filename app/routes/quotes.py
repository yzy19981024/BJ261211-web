from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
from app.database import connect, backup_database
from app.services.pricing import normalize_quote
from app.services.quote_service import latest_quotes, fuzzy_quotes, history
import re

router = APIRouter(prefix='/api/quotes', tags=['报价查询'])

class QuoteEdit(BaseModel):
    product_code: str
    product_name: str = ''
    market_price: str = ''
    discount: str = ''
    discount_factor: Optional[float] = None
    purchase_price: str = ''
    lead_time: str = ''
    quote_date: str = ''
    quote_time: str = ''
    salesperson: str = ''
    raw_quote: str = ''

@router.get('/search')
def search(codes: str = '', mode: str = 'exact'):
    """多货号精确查询或单关键词模糊查询。

    exact：按分隔符拆分货号，去重并保持顺序，返回每个货号最新一条报价。
    fuzzy：只搜索货号/名称，每个货号只保留最新命中记录，最多 10 条。
    """
    mode = (mode or 'exact').lower()
    if mode not in ('exact', 'fuzzy'):
        raise HTTPException(400, '未知查询模式')
    raw = (codes or '').strip()

    if mode == 'fuzzy':
        if not raw:
            return []
        if len(raw) > 100:
            raise HTTPException(400, '模糊查询关键词最长 100 个字符')
        return [
            {'requested_code': item['product_code'], 'quote': item}
            for item in fuzzy_quotes(raw, limit=10)
        ]

    parts = [x.strip() for x in re.split(r'[,，;；\n\r\t]+', raw)]
    parts = [x for x in parts if x]
    codes_list = list(dict.fromkeys(parts))  # 去重但保持输入顺序
    if len(codes_list) > 200:
        raise HTTPException(400, '单次最多查询 200 个货号')
    result = latest_quotes(codes_list)
    return [
        {'requested_code': code, 'quote': quote}
        for code, quote in zip(codes_list, result)
    ]

@router.get('/history/{code}')
def get_history(code:str): return history(code)

@router.put('/{quote_id}')
def edit_quote(quote_id:int, data:QuoteEdit):
    d=normalize_quote(data.model_dump())
    with connect() as db:
        cur=db.execute('''UPDATE quotes SET product_code=?,product_name=?,market_price=?,discount=?,discount_factor=?,purchase_price=?,
            recommended_discount_factor=?,recommended_discount=?,recommended_price=?,lead_time=?,quote_date=?,quote_time=?,salesperson=?,raw_quote=? WHERE id=?''',
            (d['product_code'],d['product_name'],d['market_price'],d['discount'],d['discount_factor'],d['purchase_price'],
             d['recommended_discount_factor'],d['recommended_discount'],d['recommended_price'],d['lead_time'],d['quote_date'],
             d['quote_time'],d['salesperson'],d['raw_quote'],quote_id))
        if not cur.rowcount: raise HTTPException(404,'报价记录不存在')
    return {'ok':True}

@router.delete('/{quote_id}')
def delete_quote(quote_id:int):
    backup = backup_database('before_single_delete')
    with connect() as db:
        cur=db.execute('DELETE FROM quotes WHERE id=?',(quote_id,))
        if not cur.rowcount: raise HTTPException(404,'报价记录不存在')
    return {'ok':True,'backup':backup}
