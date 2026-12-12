"""查询日志写入。

日志属于审计辅助数据，写入失败绝不能影响报价查询结果，因此统一在这里
捕获异常并记录到应用日志。空输入由调用方过滤，不写入日志。
"""
from __future__ import annotations

import logging

from app.database import connect

logger = logging.getLogger(__name__)


def log_queries(entries, queried_by: str) -> None:
    """批量写入查询日志。

    entries: [(query_text, query_type, has_result, result_count), ...]
    query_type 只能是 exact / fuzzy；空条目直接忽略。
    """
    if not queried_by or not entries:
        return
    try:
        with connect() as db:
            for query_text, query_type, has_result, result_count in entries:
                if not query_text or query_type not in ("exact", "fuzzy"):
                    continue
                db.execute(
                    "INSERT INTO query_logs(query_text, query_type, has_result, result_count, queried_by) "
                    "VALUES(?, ?, ?, ?, ?)",
                    (query_text, query_type, bool(has_result), int(result_count), queried_by),
                )
    except Exception:
        # 日志失败只记录应用日志，不改变查询响应。
        logger.exception("查询日志写入失败（不影响查询结果）")
