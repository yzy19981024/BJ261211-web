"""报价单 Excel 导出与临时下载。"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import BaseModel

from app.auth import require_user_or_admin
from app.config import DATA_DIR

router = APIRouter(prefix="/api/quote-sheet", tags=["报价单"])
EXPORT_DIR = DATA_DIR / "exports"


class SheetColumn(BaseModel):
    key: str
    label: str


class SheetRow(BaseModel):
    values: dict[str, Any] = {}
    quantity: int = 1
    actual_price: str = ""


class SheetPayload(BaseModel):
    columns: list[SheetColumn]
    rows: list[SheetRow]


def _number(value):
    try:
        text = str(value or "").replace(",", "").strip()
        return float(text) if text else None
    except (TypeError, ValueError):
        return None


@router.post("/export")
def export_sheet(payload: SheetPayload, actor: dict = Depends(require_user_or_admin)):
    columns = payload.columns[:30]
    if not columns:
        raise HTTPException(400, "请先选择复制字段")
    rows = payload.rows[:2000]
    if not rows:
        raise HTTPException(400, "报价单为空")

    wb = Workbook()
    ws = wb.active
    ws.title = "报价单"
    headers = [c.label for c in columns] + ["数量", "实际销售单价", "实际售价合计"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="24476B")
        cell.alignment = Alignment(horizontal="center")

    for row in rows:
        if row.quantity <= 0:
            continue
        quantity = int(row.quantity)
        price = _number(row.actual_price)
        total = round(price * quantity, 2) if price is not None else ""
        values = [row.values.get(c.key, "") for c in columns]
        ws.append(values + [quantity, price if price is not None else "", total])

    for index in range(1, len(headers) + 1):
        letter = get_column_letter(index)
        ws.column_dimensions[letter].width = 18
    ws.freeze_panes = "A2"

    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    stored = f"quote_sheet_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:8]}.xlsx"
    wb.save(EXPORT_DIR / stored)
    wb.close()
    return {
        "url": f"/api/quote-sheet/download/{stored}",
        "filename": "quote_sheet.xlsx",
    }


@router.get("/download/{filename}")
def download_sheet(filename: str, actor: dict = Depends(require_user_or_admin)):
    if Path(filename).name != filename or not filename.endswith(".xlsx"):
        raise HTTPException(400, "文件名无效")
    path = EXPORT_DIR / filename
    if not path.is_file():
        raise HTTPException(404, "报价单文件不存在")
    return FileResponse(
        path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename="quote_sheet.xlsx",
    )
