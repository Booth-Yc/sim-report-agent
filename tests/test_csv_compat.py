"""
脏数据兼容层测试 —— 覆盖真实导出中常见的"不规范表格"场景。

运行：python3 -m unittest discover -s tests -v
"""

import os
import tempfile
import unittest

from csv_compat import parse_csv_text, canonicalize_header, normalize_number
from tools import tool_load_csv


class TestHeaderCanonicalization(unittest.TestCase):
    def test_standard_english_headers(self):
        self.assertEqual(canonicalize_header("case"), "case")
        self.assertEqual(canonicalize_header("max_stress"), "max_stress")

    def test_chinese_headers(self):
        self.assertEqual(canonicalize_header("工况编号"), "case")
        self.assertEqual(canonicalize_header("最大应力"), "max_stress")
        self.assertEqual(canonicalize_header("安全系数"), "safety_factor")
        self.assertEqual(canonicalize_header("最大位移"), "max_displacement")

    def test_header_with_unit_and_fullwidth_paren(self):
        self.assertEqual(canonicalize_header("最大应力（MPa）"), "max_stress")
        self.assertEqual(canonicalize_header("最大位移 (mm)"), "max_displacement")

    def test_case_insensitive_and_spaces(self):
        self.assertEqual(canonicalize_header("  Max Stress  "), "max_stress")
        self.assertEqual(canonicalize_header("SAFETY FACTOR"), "safety_factor")

    def test_unknown_header_returns_none(self):
        self.assertIsNone(canonicalize_header("温度"))


class TestNumberNormalization(unittest.TestCase):
    def test_plain_number(self):
        self.assertEqual(normalize_number("185.3"), 185.3)

    def test_thousands_separator(self):
        self.assertEqual(normalize_number("1,234.5"), 1234.5)

    def test_unit_suffix(self):
        self.assertEqual(normalize_number("185.3 MPa"), 185.3)
        self.assertEqual(normalize_number("3.87mm"), 3.87)

    def test_percent(self):
        self.assertEqual(normalize_number("85%"), 0.85)

    def test_scientific_notation(self):
        self.assertEqual(normalize_number("1.9e0"), 1.9)

    def test_invalid_returns_none(self):
        self.assertIsNone(normalize_number("N/A"))
        self.assertIsNone(normalize_number(""))
        self.assertIsNone(normalize_number(None))


class TestDirtyCSV(unittest.TestCase):
    def test_chinese_headers_and_extra_columns(self):
        text = (
            "工况编号,材料,最大应力,最大位移,安全系数,温度,备注\n"
            "CASE-A,铝合金6061,185.3,2.14,1.45,25,正常\n"
            "CASE-B,结构钢Q345,341.6,3.87,0.78,30,异常\n"
        )
        rows = parse_csv_text(text)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["max_stress"], 185.3)
        self.assertEqual(rows[1]["safety_factor"], 0.78)
        self.assertEqual(rows[0]["material"], "铝合金6061")

    def test_shuffled_column_order(self):
        text = (
            "安全系数,max_stress,case,max_displacement\n"
            "1.45,185.3,CASE-A,2.14\n"
        )
        rows = parse_csv_text(text)
        self.assertEqual(rows[0]["case"], "CASE-A")
        self.assertEqual(rows[0]["max_stress"], 185.3)
        self.assertEqual(rows[0]["safety_factor"], 1.45)

    def test_comments_blank_lines_and_bom(self):
        text = (
            "\ufeff# 导出说明\n"
            "case,max_stress,max_displacement,safety_factor\n"
            "\n"
            "CASE-A,185.3,2.14,1.45\n"
            "// 分隔注释\n"
            "CASE-B,341.6,3.87,0.78\n"
        )
        rows = parse_csv_text(text)
        self.assertEqual(len(rows), 2)
        self.assertEqual([r["case"] for r in rows], ["CASE-A", "CASE-B"])

    def test_quoted_thousands_and_units(self):
        text = (
            "工况,最大应力(MPa),最大位移 mm,安全系数\n"
            "CASE-A,\"1,234.5\",3.87,85%\n"
        )
        rows = parse_csv_text(text)
        self.assertEqual(rows[0]["max_stress"], 1234.5)
        self.assertEqual(rows[0]["safety_factor"], 0.85)

    def test_missing_case_auto_numbered(self):
        text = "最大应力,最大位移,安全系数\n185.3,2.14,1.45\n"
        rows = parse_csv_text(text)
        self.assertEqual(rows[0]["case"], "CASE-1")

    def test_missing_required_column_raises(self):
        text = "case,max_stress,max_displacement\nCASE-A,185.3,2.14\n"
        with self.assertRaises(ValueError) as ctx:
            parse_csv_text(text)
        self.assertIn("安全系数", str(ctx.exception))

    def test_bad_number_raises_with_hint(self):
        text = "case,max_stress,max_displacement,safety_factor\nCASE-A,N/A,2.14,1.45\n"
        with self.assertRaises(ValueError) as ctx:
            parse_csv_text(text)
        self.assertIn("最大应力", str(ctx.exception))

    def test_empty_file_raises(self):
        with self.assertRaises(ValueError):
            parse_csv_text("  \n # only comment \n")


class TestToolLoadCSVIntegration(unittest.TestCase):
    def test_file_path_with_dirty_content(self):
        text = (
            "# ANSYS 导出\n"
            "工况编号,材料,应力(MPa),最大位移 mm,安全系数\n"
            "CASE-A,铝合金6061,185.3,2.14,1.45\n"
            "CASE-B,结构钢Q345,341.6,3.87,0.78\n"
        )
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8") as f:
            f.write(text)
            path = f.name
        try:
            rows = tool_load_csv(path)
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[1]["safety_factor"], 0.78)
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
