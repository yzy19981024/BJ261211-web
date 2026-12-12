"""报价查询、历史报价与管理员级别的单条修改/删除。"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional

from app.auth import require_admin, require_user
from app.database import connect, backup_database
from app.services.pricing import normalize_quote
from app.services.quote_service import latest_quotes, fuzzy_quotes, history
from app.services.query_logs import log_queries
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
def search(codes: str = '', mode: str = 'exact', user: dict = Depends(require_user)):
    """多货号精确查询或单关键词模糊查询。

    exact：按分隔符拆分货号，去重并保持顺序，返回每个货号最新一条报价；
           每个货号写一条查询日志（即使没有结果）。
    fuzzy：只搜索货号/名称，每个货号只保留最新命中记录，最多 10 条；
           每次关键词查询写一条日志。
    空输入不查询、不记录日志；日志写入失败不影响本次响应。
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
        rows = fuzzy_quotes(raw, limit=10)
        log_queries([(raw, 'fuzzy', bool(rows), len(rows))], user['username'])
        return [
            {'requested_code': item['product_code'], 'quote': item}
            for item in rows
        ]

    parts = [x.strip() for x in re.split(r'[,，;；\n\r\t]+', raw)]
    parts = [x for x in parts if x]
    codes_list = list(dict.fromkeys(parts))  # 去重但保持输入顺序
    if not codes_list:
        return []
    if len(codes_list) > 200:
        raise HTTPException(400, '单次最多查询 200 个货号')
    result = latest_quotes(codes_list)
    log_queries(
        [
            (code, 'exact', quote is not None, 1 if quote is not None else 0)
            for code, quote in zip(codes_list, result)
        ],
        user['username'],
    )
    return [
        {'requested_code': code, 'quote': quote}
        for code, quote in zip(codes_list, result)
    ]


@router.get('/history/{code}')
def get_history(code: str, user: dict = Depends(require_user)):
    return history(code)


@router.put('/{quote_id}')
def edit_quote(quote_id: int, data: QuoteEdit, admin: dict = Depends(require_admin)):
    d = normalize_quote(data.model_dump())
    with connect() as db:
        cur = db.execute(
            '''UPDATE quotes SET product_code=?,product_name=?,market_price=?,discount=?,discount_factor=?,purchase_price=?,
            recommended_discount_factor=?,recommended_discount=?,recommended_price=?,lead_time=?,quote_date=?,quote_time=?,salesperson=?,raw_quote=? WHERE id=?''',
            (d['product_code'], d['product_name'], d['market_price'], d['discount'], d['discount_factor'], d['purchase_price'],
             d['recommended_discount_factor'], d['recommended_discount'], d['recommended_price'], d['lead_time'], d['quote_date'],
             d['quote_time'], d['salesperson'], d['raw_quote'], quote_id),
        )
        if not cur.rowcount:
            raise HTTPException(404, '报价记录不存在')
    return {'ok': True}


@router.delete('/{quote_id}')
def delete_quote(quote_id: int, admin: dict = Depends(require_admin)):
    backup = backup_database('before_single_delete')
    with connect() as db:
        cur = db.execute('DELETE FROM quotes WHERE id=?', (quote_id,))
        if not cur.rowcount:
            raise HTTPException(404, '报价记录不存在')
    return {'ok': True, 'backup': backup}
