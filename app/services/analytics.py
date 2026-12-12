"""查询日志汇总（数据分析）的服务端筛选、分组、分页、排序与导出。

所有统计都在 PostgreSQL 内完成，页面只传筛选条件和页码，避免把全部日志
拉到浏览器。分组键固定为 query_text + query_type。
"""
from __future__ import annotations

from datetime import date, datetime
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

TYPE_LABELS = {"exact": "精确", "fuzzy": "模糊"}
SORT_OPTIONS = {"count_desc": "查询次数降序", "count_asc": "查询次数升序"}
HEADERS = ["查询内容", "类型", "查询次数", "有结果次数", "无结果次数", "最后查询时间", "查询人数"]


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def parse_filters(
    query_text: str = "",
    query_type: str = "",
    has_result: str = "",
    queried_by: str = "",
    start: str = "",
    end: str = "",
) -> tuple[str, list]:
    """把查询参数转换为参数化 WHERE 片段。

    查询内容/查询人使用包含匹配；类型、有/无结果为精确筛选；
    时间范围按日期（含起止当天）过滤 queried_at。
    """
    where = ["1=1"]
    args: list = []
    if query_text.strip():
        where.append("query_text ILIKE ? ESCAPE '\\'")
        args.append(f"%{_escape_like(query_text.strip())}%")
    if query_type in TYPE_LABELS:
        where.append("query_type = ?")
        args.append(query_type)
    flag = str(has_result).strip().lower()
    if flag in ("1", "true", "yes", "has"):
        where.append("has_result = TRUE")
    elif flag in ("0", "false", "no", "none"):
        where.append("has_result = FALSE")
    if queried_by.strip():
        where.append("queried_by ILIKE ? ESCAPE '\\'")
        args.append(f"%{_escape_like(queried_by.strip())}%")
    start_date = _parse_date(start, "查询时间起")
    end_date = _parse_date(end, "查询时间止")
    if start_date and end_date and start_date > end_date:
        raise ValueError("查询时间起不能晚于查询时间止")
    if start_date:
        where.append("queried_at >= ?::date")
        args.append(start_date)
    if end_date:
        where.append("queried_at < (?::date + INTERVAL '1 day')")
        args.append(end_date)
    return " AND ".join(where), args


def _parse_date(value: str, label: str) -> date | None:
    text = (value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"{label}格式应为 YYYY-MM-DD") from exc


def filter_summary(
    query_text: str = "", query_type: str = "", has_result: str = "",
    queried_by: str = "", start: str = "", end: str = "",
) -> dict:
    from app.database import connect

    where, args = parse_filters(query_text, query_type, has_result, queried_by, start, end)
    with connect() as db:
        row = db.execute(
            f'''SELECT COUNT(*) AS total_queries,
                       COUNT(DISTINCT queried_by) AS total_users,
                       COUNT(*) FILTER (WHERE NOT has_result) AS no_result_count
                FROM query_logs WHERE {where}''',
            args,
        ).fetchone()
    total = int(row["total_queries"] or 0)
    no_result = int(row["no_result_count"] or 0)
    return {
        "total_queries": total,
        "total_users": int(row["total_users"] or 0),
        "no_result_count": no_result,
        "no_result_rate": round(no_result * 100 / total, 2) if total else 0.0,
    }


def grouped_page(
    query_text: str = "", query_type: str = "", has_result: str = "",
    queried_by: str = "", start: str = "", end: str = "",
    sort: str = "count_desc", page: int = 1, page_size: int = 20,
) -> dict:
    from app.database import connect

    sort = sort if sort in SORT_OPTIONS else "count_desc"
    order = "query_count ASC" if sort == "count_asc" else "query_count DESC"
    page_size = max(1, min(int(page_size or 20), 100))
    page = max(1, int(page or 1))
    where, args = parse_filters(query_text, query_type, has_result, queried_by, start, end)
    with connect() as db:
        total = db.execute(
            f'SELECT COUNT(*) AS total FROM (SELECT 1 FROM query_logs WHERE {where} '
            'GROUP BY query_text, query_type) grouped',
            args,
        ).fetchone()["total"]
        pages = max(1, (int(total) + page_size - 1) // page_size)
        if page > pages:
            page = pages
        offset = (page - 1) * page_size
        rows = db.execute(
            f'''SELECT query_text, query_type,
                       COUNT(*) AS query_count,
                       COUNT(*) FILTER (WHERE has_result) AS has_result_count,
                       COUNT(*) FILTER (WHERE NOT has_result) AS no_result_count,
                       to_char(MAX(queried_at), 'YYYY-MM-DD HH24:MI:SS') AS last_queried_at,
                       COUNT(DISTINCT queried_by) AS user_count
                FROM query_logs
                WHERE {where}
                GROUP BY query_text, query_type
                ORDER BY {order}, last_queried_at DESC, query_text ASC
                LIMIT ? OFFSET ?''',
            args + [page_size, offset],
        ).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["query_type_label"] = TYPE_LABELS.get(item["query_type"], item["query_type"])
        item["query_count"] = int(item["query_count"])
        item["has_result_count"] = int(item["has_result_count"])
        item["no_result_count"] = int(item["no_result_count"])
        item["user_count"] = int(item["user_count"])
        items.append(item)
    return {
        "items": items,
        "total": int(total),
        "page": page,
        "pages": pages,
        "page_size": page_size,
        "sort": sort,
    }


def build_analytics_export(
    query_text: str = "", query_type: str = "", has_result: str = "",
    queried_by: str = "", start: str = "", end: str = "",
    sort: str = "count_desc",
) -> bytes:
    """按当前筛选和排序导出全部汇总行（不受分页限制）。"""
    from app.database import connect

    sort = sort if sort in SORT_OPTIONS else "count_desc"
    order = "query_count ASC" if sort == "count_asc" else "query_count DESC"
    where, args = parse_filters(query_text, query_type, has_result, queried_by, start, end)
    with connect() as db:
        rows = db.execute(
            f'''SELECT query_text, query_type,
                       COUNT(*) AS query_count,
                       COUNT(*) FILTER (WHERE has_result) AS has_result_count,
                       COUNT(*) FILTER (WHERE NOT has_result) AS no_result_count,
                       to_char(MAX(queried_at), 'YYYY-MM-DD HH24:MI:SS') AS last_queried_at,
                       COUNT(DISTINCT queried_by) AS user_count
                FROM query_logs
                WHERE {where}
                GROUP BY query_text, query_type
                ORDER BY {order}, last_queried_at DESC, query_text ASC''',
            args,
        ).fetchall()

    wb = Workbook()
    ws = wb.active
    ws.title = "查询分析"
    ws.append(HEADERS)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="24476B")
        cell.alignment = Alignment(horizontal="center")
    for row in rows:
        ws.append([
            row["query_text"], TYPE_LABELS.get(row["query_type"], row["query_type"]),
            int(row["query_count"]), int(row["has_result_count"]), int(row["no_result_count"]),
            row["last_queried_at"], int(row["user_count"]),
        ])
    widths = [38, 10, 12, 12, 12, 22, 10]
    for index, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(index)].width = width
    ws.freeze_panes = "A2"

    info = wb.create_sheet("导出信息")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    info.append(["导出时间", now])
    info.append(["数据行数", len(rows)])
    info.append(["查询内容筛选", query_text or "（全部）"])
    info.append(["类型筛选", TYPE_LABELS.get(query_type, "（全部）")])
    info.append(["有/无结果筛选", {"true": "有结果", "false": "无结果"}.get(str(has_result).lower(), "（全部）")])
    info.append(["查询人筛选", queried_by or "（全部）"])
    info.append(["查询时间起", start or "（不限）"])
    info.append(["查询时间止", end or "（不限）"])
    info.append(["排序方式", SORT_OPTIONS[sort]])
    out = BytesIO()
    wb.save(out)
    wb.close()
    return out.getvalue()
