"""Excel 统一模板解析和生成。导入/导出共用字段规范。"""
from openpyxl import load_workbook, Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from io import BytesIO
from datetime import datetime
from app.services.pricing import normalize_quote

TEMPLATE_VERSION = "3.0"
FIELDS = [
    ("product_code", "货号", ["产品货号", "型号", "商品编码", "SKU"], True),
    ("product_name", "名称", ["产品名称", "品名"], False),
    ("market_price", "市场价", ["原价", "市价", "吊牌价"], False),
    ("purchase_price", "采购价格", ["采购价", "折后价", "成交价"], False),
    ("discount", "折扣", ["折扣率", "折扣比例"], False),
    ("discount_factor", "折扣系数", ["折扣因子"], False),
    ("lead_time", "货期", ["交期", "交货期", "库存/货期"], False),
    ("salesperson", "报价人", ["业务员", "销售", "联系人"], False),
    ("quote_date", "报价日期", ["日期"], False),
    ("quote_time", "报价时间", ["时间"], False),
    ("raw_quote", "原始报价聊天记录文本", ["原始报价", "原始聊天记录", "聊天记录", "报价原文"], False),
    ("recommended_discount", "推荐销售折扣", [], False),
    ("recommended_discount_factor", "推荐销售折扣系数", [], False),
    ("recommended_price", "推荐销售价格", [], False),
]
HEADER_MAP = {alias: key for key, title, aliases, _ in FIELDS for alias in [title] + aliases}
HEADER_MAP.update({"原价/市场价": "market_price", "采购价": "purchase_price"})


def parse_excel(content: bytes):
    wb = load_workbook(BytesIO(content), read_only=True, data_only=True)
    ws = wb["报价数据"] if "报价数据" in wb.sheetnames else (wb["报价明细"] if "报价明细" in wb.sheetnames else wb[wb.sheetnames[0]])
    rows = ws.iter_rows()
    header_cells = next(rows, [])
    headers = [str(c.value).strip() if c.value is not None else "" for c in header_cells]
    mapping = {}
    for i, h in enumerate(headers):
        key = HEADER_MAP.get(h)
        if key and key not in mapping: mapping[key] = i
    if "product_code" not in mapping:
        raise ValueError("未找到必需列：货号")
    result = []
    id_idx = headers.index("系统记录标识") if "系统记录标识" in headers else None
    for cells in rows:
        code_idx = mapping["product_code"]
        code_cell = cells[code_idx] if code_idx < len(cells) else None
        code_value = code_cell.value if code_cell is not None else None
        if code_value is None or str(code_value).strip() == "":
            continue
        # Excel 可能把 0007 存成数字 7 并用 0000 格式显示；读取格式掩码以恢复前导零。
        if isinstance(code_value, (int, float)) and not isinstance(code_value, bool):
            fmt_mask = str(code_cell.number_format or "")
            if fmt_mask and set(fmt_mask) == {"0"} and float(code_value).is_integer():
                code_value = str(int(code_value)).zfill(len(fmt_mask))
        item = {}
        for key, _, _, _ in FIELDS:
            idx = mapping.get(key)
            cell = cells[idx] if idx is not None and idx < len(cells) else None
            value = cell.value if cell is not None else ""
            if value is None: value = ""
            if hasattr(value, "strftime"):
                value = value.strftime("%H:%M:%S" if key == "quote_time" else "%Y-%m-%d")
            if key not in ("discount_factor", "recommended_discount_factor"):
                value = str(value).strip()
            item[key] = value
        item["product_code"] = str(code_value).strip()
        if id_idx is not None and id_idx < len(cells) and cells[id_idx].value is not None:
            item["source_key"] = str(cells[id_idx].value).strip()
        result.append(normalize_quote(item))
    wb.close()
    return result


def build_export(rows, export_scope="全部有效数据", db_uid=""):
    wb = Workbook()
    ws = wb.active
    ws.title = "报价数据"
    # 上传人/上传时间附加在原有业务字段之后，保证既有字段顺序、推荐折扣高亮列
    # 和回导解析都不受影响；系统记录标识仍是最后一列并默认隐藏。
    headers = [title for _, title, _, _ in FIELDS] + ["上传人", "上传时间", "导出时间", "系统记录标识"]
    ws.append(headers)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for r in rows:
        data = [r.get(key, "") for key, _, _, _ in FIELDS]
        data.append(r.get("uploaded_by") or "")
        data.append(r.get("uploaded_at") or "")
        data.append(now)
        data.append(r.get("source_key") or (f"{db_uid}:quote:{r.get('id')}" if db_uid and r.get("id") else ""))
        ws.append(data)
        # 推荐销售折扣系数高于 0.90 时，将推荐折扣及推荐价格醒目标记。
        rec_factor = r.get("recommended_discount_factor")
        try:
            high = rec_factor is not None and float(rec_factor) > 0.90
        except (TypeError, ValueError):
            high = False
        if high:
            for col_index in (12, 13, 14):  # 推荐折扣、推荐折扣系数、推荐价格
                ws.cell(row=ws.max_row, column=col_index).fill = PatternFill("solid", fgColor="FFF0C2")
                ws.cell(row=ws.max_row, column=col_index).font = Font(bold=True, color="8A4B00")
    # 货号强制文本，避免 Excel 将前导零转成数字。
    code_col = 1
    for cell in ws.iter_cols(min_col=code_col, max_col=code_col, min_row=2):
        for c in cell: c.number_format = "@"
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="24476B")
        cell.alignment = Alignment(horizontal="center")
    for col in ws.columns:
        letter = get_column_letter(col[0].column)
        ws.column_dimensions[letter].width = min(max(max(len(str(c.value or "")) for c in col) + 3, 12), 42)
    # 系统记录标识列仅用于回导时去重，默认隐藏，用户无需手动编辑。
    ws.column_dimensions[get_column_letter(len(headers))].hidden = True
    info = wb.create_sheet("导出信息")
    for row in [("模板版本", TEMPLATE_VERSION), ("导出时间", now), ("数据条数", len(rows)), ("导出范围", export_scope)]: info.append(row)
    guide = wb.create_sheet("模板说明")
    guide.append(["模板版本", TEMPLATE_VERSION])
    guide.append(["说明", "导出时间是本次文件生成时间，不作为报价日期导入；系统记录标识列为隐藏的去重字段，请勿修改。"])
    guide.append(["价格规则", "采购价格缺失且折扣系数存在时，按原价×系数计算；采购价格和折扣系数同时存在时不自动覆盖原始值。"])
    guide.append(["折扣规则", "5折对应0.5、9折对应0.9、10折对应1.0、52折对应0.52；折扣系数列可直接填写0.52。采购价存在但折扣和系数缺失时，按采购价÷原价计算。"])
    guide.append(["推荐规则", "原系数≤0.52时推荐0.60；否则推荐原系数+0.05，最高1.00。推荐系数高于0.90时高亮。"])
    guide.append(["上传人/上传时间", "导出时自动填写，用于追溯来源；重新导入时忽略该列，以上传批次的上传人和时间为准。"])
    guide.append([])
    guide.append(["字段名称", "是否必填", "建议格式", "说明"])
    for key, title, aliases, required in FIELDS:
        fmt = "文本" if key in ("product_code", "product_name", "lead_time", "salesperson", "raw_quote") else ("数值" if key in ("discount_factor", "recommended_discount_factor", "market_price", "purchase_price", "recommended_price") else "文本/日期")
        note = "货号按文本保存，保留前导零" if key == "product_code" else ("系统计算字段，导入时会按统一规则重新计算" if key.startswith("recommended_") else "可留空")
        guide.append([title, "是" if required else "否", fmt, note])
    out = BytesIO(); wb.save(out); wb.close(); return out.getvalue()


def template_bytes(): return build_export([], "空白导入模板")
