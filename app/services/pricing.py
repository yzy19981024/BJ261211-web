"""报价价格与折扣的唯一计算入口。

Excel 导入、手动新增、编辑和数据库迁移都应调用本模块，禁止在路由或前端
另写一套计算公式，避免不同入口产生不同结果。
"""


def number(value):
    """将常见价格文本转为数字；空值或无法解析的内容返回 None。"""
    try:
        if value is None or str(value).strip() == "":
            return None
        cleaned = str(value).replace(",", "").replace("￥", "").replace("¥", "").replace("元", "")
        return float(cleaned.strip())
    except (TypeError, ValueError):
        return None


def factor(value):
    """将折扣写法统一为系数。

    规则：
    - 5折 -> 0.5，9折 -> 0.9，10折 -> 1.0；
    - 52折 -> 0.52，95折 -> 0.95；
    - 0.52/1.0 这类小于等于 1 的数值本身视为系数；
    - 带“折”的 1折按 0.1 处理，避免与系数 1.0 混淆。
    """
    try:
        if value is None or str(value).strip() == "":
            return None
        raw = str(value).strip()
        has_zhe = "折" in raw
        parsed = float(raw.replace("折", "").strip())
        if has_zhe:
            # 折扣写法：5折/9折/10折 -> 0.5/0.9/1.0；52折/95折 -> 0.52/0.95。
            return parsed / 10 if parsed <= 10 else parsed / 100
        # 无“折”时，<=1 视为已是系数；1-10 按十分制；>10 按百分制。
        if parsed <= 1:
            return parsed
        return parsed / 10 if parsed <= 10 else parsed / 100
    except (TypeError, ValueError):
        return None


def fmt(value):
    """输出最多四位小数的简洁数字文本。"""
    if value is None:
        return ""
    return f"{value:.4f}".rstrip("0").rstrip(".")


def normalize_quote(data):
    """规范报价字段，并按已确认规则补齐可推导值。

    关键约束：采购价和折扣系数同时有值时，即使计算结果不一致，也保留两
    个原始值；只有其中一方缺失时才推算。市场价缺失或为 0 时不推算。
    """
    result = dict(data)
    market_price = number(result.get("market_price"))
    purchase_raw = result.get("purchase_price", "")
    discount_raw = result.get("discount_factor")
    if discount_raw in (None, ""):
        discount_raw = result.get("discount", "")

    discount_factor = factor(discount_raw)
    purchase_price = number(purchase_raw)
    # 只有采购价为空白时才允许补算；无法解析的“面议/待定”等原文必须保留。
    purchase_is_blank = not str(purchase_raw if purchase_raw is not None else "").strip()

    # 采购价缺失且市场价有效：市场价 × 折扣系数；市场价为 0 视为不可推算。
    if purchase_is_blank and discount_factor is not None and market_price not in (None, 0):
        purchase_price = market_price * discount_factor
        result["purchase_price"] = fmt(purchase_price)
    # 折扣系数缺失：采购价 ÷ 市场价；市场价为 0 时不计算。
    elif discount_factor is None and purchase_price is not None and market_price not in (None, 0):
        discount_factor = purchase_price / market_price

    result["discount_factor"] = discount_factor
    if result.get("discount") in (None, "") and discount_factor is not None:
        result["discount"] = fmt(discount_factor * 100) + "折"

    # 推荐折扣：原系数 <= 0.52 时固定推荐 0.60；否则加 0.05，最高 1.00。
    recommended_factor = None
    if discount_factor is not None:
        recommended_factor = (
            0.60 if discount_factor <= 0.52
            else min(discount_factor + 0.05, 1.00)
        )

    result["recommended_discount_factor"] = recommended_factor
    result["recommended_discount"] = (
        fmt(recommended_factor * 100) + "折"
        if recommended_factor is not None else ""
    )
    result["recommended_price"] = (
        fmt(market_price * recommended_factor)
        if market_price not in (None, 0) and recommended_factor is not None else ""
    )
    return result
