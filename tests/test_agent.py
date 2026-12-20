"""
单元测试 —— 覆盖配置校验、工具层、编排层、渲染层。

运行：python3 -m unittest discover -s tests -v
约定：测试只依赖标准库，不联网、不依赖真实文件之外的资源。
"""

import os
import tempfile
import unittest

from config import AnalysisConfig
from tools import (
    tool_load_csv, tool_statistics, tool_detect_outliers,
    tool_safety_judgement, tool_rank,
)
from agent import SimReportAgent, build_report
from render import render_html
from narrate import narrate, build_facts, build_user_prompt, SYSTEM_PROMPT


SAMPLE_CSV = (
    "case,max_stress,max_displacement,safety_factor\n"
    "CASE-01,100,1.0,1.5\n"
    "CASE-02,110,1.1,1.4\n"
    "CASE-03,300,3.0,0.8\n"
)


def make_csv(content=SAMPLE_CSV):
    """创建临时 CSV，返回路径；由调用方负责删除。"""
    f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8")
    f.write(content)
    f.close()
    return f.name


class TestConfig(unittest.TestCase):
    def test_defaults_valid(self):
        cfg = AnalysisConfig()
        self.assertEqual(cfg.safety_limit, 1.0)
        self.assertEqual(cfg.top_n, 3)

    def test_rejects_bad_safety_limit(self):
        with self.assertRaises(ValueError):
            AnalysisConfig(safety_limit=0)

    def test_rejects_bad_top_n(self):
        with self.assertRaises(ValueError):
            AnalysisConfig(top_n=100)

    def test_env_override(self):
        os.environ["SIMREPORT_SAFETY_LIMIT"] = "1.3"
        try:
            self.assertEqual(AnalysisConfig.from_env().safety_limit, 1.3)
        finally:
            del os.environ["SIMREPORT_SAFETY_LIMIT"]


class TestTools(unittest.TestCase):
    def setUp(self):
        self.path = make_csv()
        self.rows = tool_load_csv(self.path)

    def tearDown(self):
        os.unlink(self.path)

    def test_load_csv_parses_numbers(self):
        self.assertEqual(len(self.rows), 3)
        self.assertIsInstance(self.rows[0]["max_stress"], float)

    def test_load_csv_missing_column(self):
        p = make_csv("case,max_stress\nA,100\n")
        try:
            with self.assertRaises(ValueError):
                tool_load_csv(p)
        finally:
            os.unlink(p)

    def test_load_csv_bad_number(self):
        p = make_csv("case,max_stress,max_displacement,safety_factor\nA,oops,1,1.5\n")
        try:
            with self.assertRaises(ValueError):
                tool_load_csv(p)
        finally:
            os.unlink(p)

    def test_statistics(self):
        st = tool_statistics(self.rows, "max_stress")
        self.assertEqual(st["count"], 3)
        self.assertAlmostEqual(st["max"], 300.0)
        self.assertAlmostEqual(st["min"], 100.0)

    def test_statistics_empty(self):
        self.assertIsNone(tool_statistics([], "max_stress"))

    def test_detect_outliers(self):
        out = tool_detect_outliers(self.rows, "max_stress", threshold=1.0)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["case"], "CASE-03")

    def test_no_outliers_when_identical(self):
        p = make_csv("case,max_stress,max_displacement,safety_factor\nA,100,1,1.5\nB,100,1,1.5\n")
        try:
            rows = tool_load_csv(p)
            self.assertEqual(tool_detect_outliers(rows, "max_stress"), [])
        finally:
            os.unlink(p)

    def test_safety_judgement(self):
        bad = tool_safety_judgement(self.rows, limit=1.0)
        self.assertEqual([b["case"] for b in bad], ["CASE-03"])

    def test_rank_top_n(self):
        top = tool_rank(self.rows, "max_stress", top=2)
        self.assertEqual([r["case"] for r in top], ["CASE-03", "CASE-02"])

    def test_rank_does_not_mutate_input(self):
        before = [r["case"] for r in self.rows]
        tool_rank(self.rows, "max_stress")
        self.assertEqual([r["case"] for r in self.rows], before)


class TestAgent(unittest.TestCase):
    def setUp(self):
        self.path = make_csv()

    def tearDown(self):
        os.unlink(self.path)

    def test_trace_has_seven_steps(self):
        agent = SimReportAgent(self.path)
        data = agent.run()
        self.assertEqual(len(data["trace"]), 7)
        self.assertEqual(data["trace"][0]["step"], 0)

    def test_end_to_end_html(self):
        html, data = build_report(self.path)
        self.assertIn("<html", html)
        self.assertIn("仿真分析报告", html)
        self.assertEqual(len(data["unsafe"]), 1)

    def test_report_escapes_html(self):
        """渲染层要转义数据中的特殊字符，防止破坏 HTML 结构。"""
        html = render_html({
            "rows": [{"case": "<script>"}], "stats": {},
            "outliers": [{"case": "<b>x</b>", "value": 1, "deviation": 2.0}],
            "unsafe": [], "trace": [], "limit": 1.0,
        })
        self.assertNotIn("<b>x</b>", html)
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", html)

    def test_missing_file_raises_value_error(self):
        agent = SimReportAgent("/nonexistent/file.csv")
        with self.assertRaises(ValueError):
            agent.run()


class TestNarration(unittest.TestCase):
    """解读层：只做叙述不做决策，且失败一律降级。"""

    def setUp(self):
        path = make_csv()
        try:
            self.data = SimReportAgent(path).run()
        finally:
            os.unlink(path)

    def test_no_callable_returns_none(self):
        """未注入模型时返回 None，报告不带解读区块（离线降级）。"""
        self.assertIsNone(narrate(self.data, None))

    def test_build_facts_contains_calculated_facts_only(self):
        facts = build_facts(self.data)
        self.assertIn("安全系数判据下限", facts)
        self.assertIn("不达标工况", facts)
        self.assertIn("CASE-03", facts)  # 已算出的异常工况
        self.assertIn("300.00", facts)

    def test_user_prompt_wraps_facts(self):
        prompt = build_user_prompt(self.data)
        self.assertIn(build_facts(self.data), prompt)
        self.assertIn("工程解读", prompt)

    def test_system_prompt_forbids_fabrication(self):
        self.assertIn("不得编造", SYSTEM_PROMPT)
        self.assertIn("不得输出表格", SYSTEM_PROMPT)

    def test_narrate_returns_model_text(self):
        self.assertEqual(narrate(self.data, lambda s, u: "  解读文字  "), "解读文字")

    def test_narrate_degrades_on_exception(self):
        def boom(s, u):
            raise RuntimeError("model down")
        self.assertIsNone(narrate(self.data, boom))

    def test_narrate_degrades_on_empty(self):
        self.assertIsNone(narrate(self.data, lambda s, u: "   "))
        self.assertIsNone(narrate(self.data, lambda s, u: None))

    def test_render_includes_narration_when_given(self):
        html = render_html(self.data, narration="整体风险偏高。\n建议复核边界条件。")
        self.assertIn("工程解读（AI 生成", html)
        self.assertIn("整体风险偏高。", html)
        self.assertIn("<p>建议复核边界条件。</p>", html)

    def test_render_omits_narration_when_none(self):
        html = render_html(self.data)
        self.assertNotIn("工程解读（AI 生成", html)

    def test_render_escapes_narration_html(self):
        """模型输出不可信，必须转义，防止注入破坏报告结构。"""
        html = render_html(self.data, narration="<script>alert(1)</script>")
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_build_report_offline_matches_online_numbers(self):
        """有无 AI 解读，确定性数字与结论必须一致。"""
        path = make_csv()
        try:
            off_html, off_data = build_report(path)
            on_html, _ = build_report(path, call_llm=lambda s, u: "AI 解读段落")
            self.assertIn("AI 解读段落", on_html)
            self.assertNotIn("AI 解读段落", off_html)
            for key in ("unsafe", "outliers", "risk_top"):
                self.assertEqual(off_data[key], self.data[key])
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
