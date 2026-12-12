"""PostgreSQL 占位符适配与数据分析筛选参数的单元测试（不连接数据库）。"""
import unittest

from app.database import adapt_sql
from app.services.analytics import parse_filters


class SqlAdapterTest(unittest.TestCase):
    def test_question_marks_become_psycopg_placeholders(self):
        self.assertEqual(
            adapt_sql("SELECT * FROM quotes WHERE product_code=? AND id=?"),
            "SELECT * FROM quotes WHERE product_code=%s AND id=%s",
        )

    def test_question_mark_inside_literal_is_untouched(self):
        self.assertEqual(
            adapt_sql("SELECT '?' AS q, \"a?b\" FROM t WHERE x=?"),
            "SELECT '?' AS q, \"a?b\" FROM t WHERE x=%s",
        )

    def test_escaped_single_quote(self):
        self.assertEqual(adapt_sql("SELECT 'it''s ?' WHERE id=?"), "SELECT 'it''s ?' WHERE id=%s")

    def test_date_cast_placeholder(self):
        self.assertEqual(adapt_sql("queried_at >= ?::date"), "queried_at >= %s::date")


class AnalyticsFilterTest(unittest.TestCase):
    def test_empty_filters(self):
        where, args = parse_filters()
        self.assertEqual(where, "1=1")
        self.assertEqual(args, [])

    def test_filters_are_parameterized(self):
        where, args = parse_filters(
            query_text="0007", query_type="exact", has_result="false",
            queried_by="张三", start="2026-12-01", end="2026-12-12",
        )
        self.assertIn("query_text ILIKE ?", where)
        self.assertIn("query_type = ?", where)
        self.assertIn("has_result = FALSE", where)
        self.assertIn("queried_at >= ?::date", where)
        self.assertIn("queried_at < (?::date + INTERVAL '1 day')", where)
        self.assertEqual(len(args), 5)

    def test_invalid_date_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_filters(start="2026/12/01")

    def test_start_after_end_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_filters(start="2026-12-12", end="2026-12-01")


if __name__ == "__main__":
    unittest.main()
