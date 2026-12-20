"""
SimReport Agent —— 仿真数据自动分析并生成结构化报告（工程化版本）。

展示 Agent 的「规划 → 工具调用 → 观察 → 汇总」闭环，同时演示真实工程的必备素养：
配置与逻辑分离、输入校验、结构化日志、异常降级、可测试的分层架构。
纯 Python 标准库，无外部 API、无第三方依赖。

运行：
    python3 agent.py examples/demo.csv
    python3 agent.py examples/demo.csv -o report.html
    python3 agent.py --selftest          # 内置冒烟自检
"""

import argparse
import logging
import os
import sys

from config import AnalysisConfig
from tools import (
    tool_load_csv, tool_statistics, tool_detect_outliers,
    tool_safety_judgement, tool_rank,
)
from discover import discover_result_file
from render import render_html
from narrate import narrate, llm_callable_from_env, build_user_prompt

logger = logging.getLogger("simreport")


class SimReportAgent:
    """编排层：规划任务、调用工具、记录轨迹、汇总结果。"""

    def __init__(self, csv_path, config=None):
        self.csv_path = csv_path
        self.config = config or AnalysisConfig.from_env()
        self.trace = []
        self.discovery = None  # 文件夹发现结果（传文件夹时填充）

    def _log(self, step, action, result_summary):
        entry = {"step": step, "action": action, "result": result_summary}
        self.trace.append(entry)
        logger.info("步骤%d %s → %s", step, action, result_summary)
        return entry

    def plan(self):
        """规划：把任务目标拆成可执行的子任务序列。"""
        tasks = [
            ("载入仿真数据", "tool_load_csv"),
            ("统计关键指标分布", "tool_statistics"),
            ("检测异常工况", "tool_detect_outliers"),
            ("安全系数判据筛查", "tool_safety_judgement"),
            ("风险工况排序", "tool_rank"),
            ("生成结构化报告", "render_html"),
        ]
        self._log(0, "规划任务分解", f"拆分为 {len(tasks)} 个子任务")
        return tasks

    def execute(self):
        """执行：按计划调用工具，逐步观察结果。"""
        cfg = self.config
        # 入口支持两种路径：单个 CSV，或一个导出的文件夹（自动发现结果表）。
        if os.path.isdir(self.csv_path):
            found = discover_result_file(self.csv_path)
            self.discovery = found
            rows = found["rows"]
            self._log(1, "调用 discover_result_file",
                      f"扫描 {found['scanned']} 个文件，从 {found['name']} 载入 {len(rows)} 个工况")
        else:
            rows = tool_load_csv(self.csv_path, cfg)
            self._log(1, "调用 tool_load_csv", f"载入 {len(rows)} 个工况")

        stats = {k: tool_statistics(rows, k) for k in
                 (cfg.stress_key, cfg.displacement_key, cfg.safety_key)}
        self._log(2, "调用 tool_statistics", "完成 3 项指标描述性统计")

        outliers = tool_detect_outliers(rows, cfg.stress_key, threshold=cfg.outlier_sigma)
        self._log(3, "调用 tool_detect_outliers", f"发现 {len(outliers)} 个应力异常工况")

        unsafe = tool_safety_judgement(rows, limit=cfg.safety_limit, key=cfg.safety_key)
        self._log(4, "调用 tool_safety_judgement", f"发现 {len(unsafe)} 个安全系数不达标工况")

        risk_top = tool_rank(rows, cfg.stress_key, top=cfg.top_n)
        labels = ", ".join(r["case"] for r in risk_top) or "无"
        self._log(5, "调用 tool_rank", f"识别应力最高的 {len(risk_top)} 个工况：{labels}")

        return {"rows": rows, "stats": stats, "outliers": outliers,
                "unsafe": unsafe, "risk_top": risk_top}

    def run(self):
        """完整执行规划 → 执行 → 汇总。"""
        self.plan()
        data = self.execute()
        self._log(6, "汇总生成报告", "整合分析结果，输出 HTML 报告")
        data["trace"] = self.trace
        data["limit"] = self.config.safety_limit
        data["source"] = (self.discovery["name"] if self.discovery
                          else os.path.basename(self.csv_path))
        return data


def build_report(csv_path, config=None, call_llm=None):
    """便捷 API：一步得到渲染好的 HTML 字符串，方便被其他程序调用。

    call_llm: 可选的模型回调 call_llm(system, user) -> str。传入才会生成 AI 解读；
              不传或失败则报告照常输出（离线降级），数字与判据完全不受影响。
    """
    agent = SimReportAgent(csv_path, config)
    data = agent.run()
    narration = narrate(data, call_llm) if call_llm else None
    return render_html(data, narration=narration), data


def _selftest():
    """内置冒烟自检：无需 pytest，验证核心链路可用。"""
    import tempfile
    sample = (
        "case,max_stress,max_displacement,safety_factor\n"
        "A,100,1.0,1.5\nB,110,1.1,1.4\nC,300,3.0,0.8\n"
    )
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8") as f:
        f.write(sample)
        path = f.name
    try:
        html, data = build_report(path)
        assert len(data["rows"]) == 3
        assert len(data["unsafe"]) == 1
        assert "<html" in html
        print("[selftest] 通过：3 工况 / 1 不达标 / 报告已生成")
    finally:
        os.unlink(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description="SimReport Agent · 仿真报告自动生成")
    parser.add_argument("csv", nargs="?",
                        help="仿真结果 CSV 路径，或 ANSYS 导出的文件夹（自动发现结果表）")
    parser.add_argument("-o", "--output", default="report.html", help="输出 HTML 路径")
    parser.add_argument("-v", "--verbose", action="store_true", help="输出详细日志")
    parser.add_argument("--ai", action="store_true",
                        help="启用 AI 工程解读（需配置 SIMREPORT_LLM_* 环境变量；未配置则自动离线降级）")
    parser.add_argument("--selftest", action="store_true", help="运行内置冒烟自检")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="[%(levelname)s] %(message)s",
    )

    if args.selftest:
        _selftest()
        return 0

    if not args.csv:
        parser.error("请提供 CSV 路径，或使用 --selftest")

    try:
        config = AnalysisConfig.from_env()
        agent = SimReportAgent(args.csv, config)
        data = agent.run()

        narration = None
        if args.ai:
            call = llm_callable_from_env()
            if call is None:
                logger.warning("--ai 已指定，但未配置 SIMREPORT_LLM_BASE_URL / API_KEY，"
                               "本次按离线报告生成（数字不受影响）")
            else:
                narration = narrate(data, call)
                logger.info("AI 工程解读：%s", "已生成" if narration else "调用失败，已降级")
        html = render_html(data, narration=narration)
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(html)
    except (ValueError, OSError) as exc:
        logger.error("生成失败：%s", exc)
        return 1

    print(f"\n[Agent] 报告已生成：{os.path.abspath(args.output)}")
    print(f"[Agent] 结论：{len(data['unsafe'])} 个工况安全系数不达标，"
          f"{len(data['outliers'])} 个应力异常。")
    if args.ai:
        print(f"[Agent] AI 解读：{'已写入报告' if narration else '未生成（报告仍完整）'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
