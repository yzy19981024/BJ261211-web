"""管理员数据分析 API：汇总、筛选、分页、排序和导出。"""
from __future__ import annotations

from datetime import datetime
from io import BytesIO

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from app.auth import require_admin
from app.services import analytics

router = APIRouter(
    prefix="/api/admin/analytics",
    tags=["数据分析"],
    dependencies=[Depends(require_admin)],
)


@router.get("")
def analytics_page(
    query_text: str = "",
    query_type: str = "",
    has_result: str = "",
    queried_by: str = "",
    start: str = "",
    end: str = "",
    sort: str = "count_desc",
    page: int = 1,
    page_size: int = Query(20, ge=1, le=100),
):
    try:
        summary = analytics.filter_summary(
            query_text=query_text, query_type=query_type, has_result=has_result,
            queried_by=queried_by, start=start, end=end,
        )
        data = analytics.grouped_page(
            query_text=query_text, query_type=query_type, has_result=has_result,
            queried_by=queried_by, start=start, end=end,
            sort=sort, page=page, page_size=page_size,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {
        "summary": summary,
        "items": data["items"],
        "total": data["total"],
        "page": data["page"],
        "pages": data["pages"],
        "page_size": data["page_size"],
        "sort": data["sort"],
    }


@router.get("/export")
def analytics_export(
    query_text: str = "",
    query_type: str = "",
    has_result: str = "",
    queried_by: str = "",
    start: str = "",
    end: str = "",
    sort: str = "count_desc",
):
    try:
        # 先确认当前筛选下有汇总行，无数据时给前端明确提示。
        check = analytics.grouped_page(
            query_text=query_text, query_type=query_type, has_result=has_result,
            queried_by=queried_by, start=start, end=end,
            sort=sort, page=1, page_size=1,
        )
        if not check["total"]:
            raise HTTPException(400, "当前筛选条件下没有可导出的数据")
        content = analytics.build_analytics_export(
            query_text=query_text, query_type=query_type, has_result=has_result,
            queried_by=queried_by, start=start, end=end, sort=sort,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    filename = f"query_analytics_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return StreamingResponse(
        BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
