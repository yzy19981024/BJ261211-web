import unittest
from app.services.pricing import normalize_quote
from app.services.excel_service import build_export, parse_excel
from openpyxl import load_workbook
from io import BytesIO

class PricingRulesTest(unittest.TestCase):
    def test_discount_to_purchase_and_recommendation(self):
        d=normalize_quote({'market_price':'1000','discount':'52折','purchase_price':''})
        self.assertEqual(d['discount_factor'],0.52)
        self.assertEqual(d['purchase_price'],'520')
        self.assertEqual(d['recommended_discount_factor'],0.60)
        self.assertEqual(d['recommended_price'],'600')

    def test_discount_conversion_examples(self):
        # 5折=0.5、52折=0.52；9折=0.9、10折=1.0、1折=0.1。
        for discount, expected in [
            ('5折', 0.5), ('52折', 0.52), ('9折', 0.9),
            ('10折', 1.0), ('1折', 0.1), ('5.5折', 0.55),
        ]:
            d = normalize_quote({'market_price': '1000', 'discount': discount, 'purchase_price': ''})
            self.assertAlmostEqual(d['discount_factor'], expected, places=4, msg=discount)

    def test_purchase_to_discount(self):
        d=normalize_quote({'market_price':'1000','purchase_price':'550','discount':''})
        self.assertEqual(d['discount_factor'],0.55)
        self.assertEqual(d['discount'],'55折')

    def test_inconsistent_values_are_not_overwritten(self):
        d=normalize_quote({'market_price':'1000','purchase_price':'500','discount_factor':0.60,'discount':'60折'})
        self.assertEqual(d['purchase_price'],'500')
        self.assertEqual(d['discount_factor'],0.60)
        self.assertEqual(d['discount'],'60折')

    def test_zero_market_price_does_not_infer_purchase_or_recommended_price(self):
        # 市场价为 0 时只保留原始输入，不补算采购价，也不生成推荐销售价格。
        d=normalize_quote({'market_price':'0','discount':'52折','purchase_price':''})
        self.assertEqual(d['purchase_price'],'')
        self.assertEqual(d['discount_factor'],0.52)
        self.assertEqual(d['recommended_discount_factor'],0.60)
        self.assertEqual(d['recommended_price'],'')

    def test_unparseable_purchase_price_is_preserved(self):
        # “面议”等无法解析的采购价不能被市场价×系数覆盖。
        d=normalize_quote({'market_price':'1000','discount':'52折','purchase_price':'面议'})
        self.assertEqual(d['purchase_price'],'面议')
        self.assertEqual(d['discount_factor'],0.52)
        self.assertEqual(d['recommended_price'],'600')

    def test_recommended_discount_cap(self):
        d=normalize_quote({'market_price':'100','discount_factor':0.98})
        self.assertEqual(d['recommended_discount_factor'],1.0)
        self.assertEqual(d['recommended_price'],'100')

    def test_export_template_roundtrip_preserves_text_and_fields(self):
        row={'id':7,'product_code':'0007','product_name':'测试产品','market_price':'1000','purchase_price':'520',
             'discount':'52折','discount_factor':0.52,'recommended_discount_factor':0.6,
             'recommended_discount':'60折','recommended_price':'600','lead_time':'现货','quote_date':'2026-12-10',
             'raw_quote':'原始聊天文本','source_key':'db:quote:7'}
        content=build_export([row],'测试范围','db')
        parsed=parse_excel(content)
        self.assertEqual(parsed[0]['product_code'],'0007')
        self.assertEqual(parsed[0]['purchase_price'],'520')
        self.assertEqual(parsed[0]['discount_factor'],0.52)
        self.assertEqual(parsed[0]['raw_quote'],'原始聊天文本')
        self.assertEqual(parsed[0]['source_key'],'db:quote:7')

if __name__=='__main__': unittest.main()
