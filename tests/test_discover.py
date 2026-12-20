"""
文件夹发现层测试 —— 模拟 ANSYS 导出目录，验证自动挑结果表的准确性与降级。
"""

import os
import shutil
import tempfile
import unittest

from discover import discover_result_file, sniff_score
from agent import SimReportAgent, build_report

RESULT_TABLE = (
    "工况编号,最大应力(MPa),最大位移 mm,安全系数\n"
    "CASE-A,185.3,2.14,1.45\n"
    "CASE-B,\"1,234.5\",3.87,0.78\n"
)


def write(path, content, binary=False):
    mode = "wb" if binary else "w"
    kwargs = {} if binary else {"encoding": "utf-8"}
    with open(path, mode, **kwargs) as f:
        f.write(content)


class TestSniffScore(unittest.TestCase):
    def test_result_table_scores_high(self):
        score, fields = sniff_score(RESULT_TABLE)
        self.assertGreaterEqual(score, 800)
        self.assertIn("max_stress", fields)
        self.assertIn("safety_factor", fields)

    def test_log_scores_zero(self):
        score, _ = sniff_score("ANSYS SOLVER LOG\niteration 100 converged\n")
        self.assertEqual(score, 0)

    def test_empty_scores_zero(self):
        self.assertEqual(sniff_score("")[0], 0)


class TestDiscover(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_picks_table_among_binary_log_and_decoy(self):
        write(os.path.join(self.d, "model.rst"), b"\x00\x01\x02BINARY", binary=True)
        write(os.path.join(self.d, "solve.log"), "iteration 100 converged\n")
        write(os.path.join(self.d, "mesh_stats.csv"), "node,x\n1,0.5\n2,0.6\n")
        sub = os.path.join(self.d, "Results")
        os.makedirs(sub)
        write(os.path.join(sub, "应力汇总.txt"), RESULT_TABLE)
        found = discover_result_file(self.d)
        self.assertEqual(found["name"], "应力汇总.txt")
        self.assertEqual(len(found["rows"]), 2)
        self.assertAlmostEqual(found["rows"][1]["max_stress"], 1234.5)
        self.assertEqual(found["scanned"], 3)

    def test_single_file_input(self):
        p = os.path.join(self.d, "r.csv")
        write(p, RESULT_TABLE)
        found = discover_result_file(p)
        self.assertEqual(found["name"], "r.csv")
        self.assertEqual(len(found["rows"]), 2)

    def test_prefers_result_named_table(self):
        write(os.path.join(self.d, "a_table.csv"), RESULT_TABLE)
        write(os.path.join(self.d, "stress_report.csv"), RESULT_TABLE)
        found = discover_result_file(self.d)
        self.assertIn("stress", found["name"].lower())

    def test_no_table_raises_clear_error(self):
        write(os.path.join(self.d, "model.rst"), b"\x00\x01", binary=True)
        write(os.path.join(self.d, "solve.log"), "iteration 100 converged\n")
        with self.assertRaises(ValueError) as ctx:
            discover_result_file(self.d)
        self.assertIn("没找到可解析的结果表", str(ctx.exception))
        self.assertIn(".rst", str(ctx.exception))

    def test_missing_path_raises(self):
        with self.assertRaises(ValueError):
            discover_result_file(os.path.join(self.d, "nope"))


class TestAgentWithFolder(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_agent_accepts_folder(self):
        write(os.path.join(self.d, "model.rst"), b"\x00\x01", binary=True)
        write(os.path.join(self.d, "report.csv"), RESULT_TABLE)
        agent = SimReportAgent(self.d)
        data = agent.run()
        self.assertEqual(len(data["rows"]), 2)
        self.assertEqual(data["source"], "report.csv")
        self.assertEqual(len(data["trace"]), 7)  # 轨迹步数不变
        self.assertIn("discover_result_file", data["trace"][1]["action"])

    def test_build_report_folder_html(self):
        write(os.path.join(self.d, "report.csv"), RESULT_TABLE)
        html, data = build_report(self.d)
        self.assertIn("<html", html)
        self.assertIn("report.csv", html)
        self.assertEqual(len(data["unsafe"]), 1)


if __name__ == "__main__":
    unittest.main()
