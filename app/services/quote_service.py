"""报价查询服务：集中维护最新报价与历史报价的 SQL 排序规则。"""
from app.database import connect


def latest_quotes(codes):
    """按传入货号顺序返回每个货号最新的一条报价；不存在时返回 None。"""
    results = []
    with connect() as db:
        for code in codes:
            row = db.execute(
                """SELECT q.*, b.filename AS batch_filename
                   FROM quotes q
                   LEFT JOIN batches b ON b.id = q.batch_id
                   WHERE q.product_code = ?
                   ORDER BY q.quote_date DESC, q.quote_time DESC, q.id DESC
                   LIMIT 1""",
                (code,),
            ).fetchone()
            results.append(dict(row) if row else None)
    return results


def _like_escape(value):
    """转义 LIKE 通配符，保证用户输入按字面匹配。"""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def fuzzy_quotes(keyword, limit=10):
    """模糊查询货号/名称，每个货号只保留最新一条命中记录。

    命中范围仅限 product_code 和 product_name；结果按匹配优先级和报价时间排序。
    PostgreSQL 使用 ILIKE 保持“英文不区分大小写”的原有规则。
    """
    keyword = (keyword or "").strip()
    if not keyword:
        return []
    escaped = _like_escape(keyword)
    contains = f"%{escaped}%"
    prefix = f"{escaped}%"
    with connect() as db:
        rows = db.execute(
            """WITH matched AS (
                   SELECT q.*, b.filename AS batch_filename,
                          CASE
                            WHEN lower(q.product_code) = lower(?) THEN 0
                            WHEN q.product_code ILIKE ? ESCAPE '\\' THEN 1
                            WHEN q.product_code ILIKE ? ESCAPE '\\' THEN 2
                            WHEN q.product_name ILIKE ? ESCAPE '\\' THEN 3
                            ELSE 4
                          END AS match_rank,
                          ROW_NUMBER() OVER (
                            PARTITION BY q.product_code
                            ORDER BY q.quote_date DESC, q.quote_time DESC, q.id DESC
                          ) AS rn
                   FROM quotes q
                   LEFT JOIN batches b ON b.id = q.batch_id
                   WHERE q.product_code ILIKE ? ESCAPE '\\'
                      OR q.product_name ILIKE ? ESCAPE '\\'
               )
               SELECT * FROM matched
               WHERE rn = 1
               ORDER BY match_rank ASC, quote_date DESC, quote_time DESC, id DESC
               LIMIT ?""",
            (keyword, prefix, contains, contains, contains, contains, limit),
        ).fetchall()
        return [dict(row) for row in rows]


def history(code):
    """返回指定货号全部报价历史，保留完整原始报价并按最新优先排序。"""
    with connect() as db:
        rows = db.execute(
            """SELECT q.*, b.filename
               FROM quotes q
               LEFT JOIN batches b ON b.id = q.batch_id
               WHERE q.product_code = ?
               ORDER BY q.quote_date DESC, q.quote_time DESC, q.id DESC""",
            (code,),
        ).fetchall()
        return [dict(row) for row in rows]
