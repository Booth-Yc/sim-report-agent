"""dyna_to_csv 转换工具测试：模拟 LS-PrePost ASCII 曲线导出。"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dyna_to_csv import build_rows, main, parse_curve
from csv_compat import parse_csv_text
from discover import discover_result_file


class TestDynaToCsv(unittest.TestCase):
    def test_parse_curve_tolerates_comments_header_and_units(self):
        text = (
            "$ LS-PrePost ASCII curve\n"
            "# time, von mises stress\n"
            "time,stress\n"
            "0.0, 1.85E+02 MPa\n"
            "0.001, 3.126e2\n"
            "0.002, 560.2\n"
            "\n"
        )
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
            f.write(text)
            path = f.name
        try:
            pts = parse_curve(path)
            self.assertEqual(len(pts), 3)
            self.assertAlmostEqual(pts[0][0], 0.0)
            self.assertAlmostEqual(pts[0][1], 185.0)
            self.assertAlmostEqual(pts[2][1], 560.2)
        finally:
            os.unlink(path)

    def test_build_rows_safety_factor(self):
        stress = [(0.0, 185.3), (0.01, 550.0), (0.02, 0.0)]
        disp = [(0.0, 2.14), (0.01, 7.9), (0.02, 0.0)]
        rows = build_rows(stress, disp, 550.0)
        self.assertEqual(len(rows), 3)
        self.assertAlmostEqual(rows[0]["safety_factor"], 2.968, places=2)
        self.assertAlmostEqual(rows[1]["safety_factor"], 1.0, places=3)
        self.assertEqual(rows[2]["safety_factor"], 999.0)
        self.assertEqual(rows[1]["case"], "T=0.01s")

    def test_end_to_end_to_simreport(self):
        """曲线 → 工具 → CSV → SimReport 自动发现 + 解析，全链路通。"""
        with tempfile.TemporaryDirectory() as d:
            stress_path = os.path.join(d, "max_stress.txt")
            disp_path = os.path.join(d, "max_disp.txt")
            out_path = os.path.join(d, "dyna_result.csv")
            with open(stress_path, "w") as f:
                f.write("time,stress\n0.0,185.3\n0.001,312.6\n0.002,560.2\n")
            with open(disp_path, "w") as f:
                f.write("time,disp\n0.0,2.14\n0.001,3.87\n0.002,7.91\n")
            main(["--stress", stress_path, "--disp", disp_path,
                  "--yield", "550", "-o", out_path])
            found = discover_result_file(out_path)
            self.assertEqual(found["score"], 800)
            self.assertEqual(len(found["rows"]), 3)
            self.assertAlmostEqual(found["rows"][2]["safety_factor"], 0.982, places=2)
            self.assertEqual(len(parse_csv_text(found["text"])), 3)


if __name__ == "__main__":
    unittest.main()
