"""
SimReport Agent —— 仿真数据自动分析并生成结构化报告。
纯 Python 标准库实现，展示 Agent 的「规划 → 工具调用 → 观察 → 汇总」闭环。
无外部 API、无第三方依赖。

运行：
    python3 agent.py examples/demo.csv
    python3 agent.py examples/demo.csv -o report.html
"""

import csv
import json
import math
import os
import sys
import datetime


# ============ 工具层：Agent 可调用的原子能力 ============

def tool_load_csv(path):
    """工具：读取仿真结果 CSV。"""
    with open(path, "r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k in ("max_stress", "max_displacement", "safety_factor"):
            if k in r:
                r[k] = float(r[k])
    return rows


def tool_statistics(rows, key):
    """工具：对某指标做描述性统计。"""
    vals = [r[key] for r in rows if key in r and isinstance(r[key], (int, float))]
    if not vals:
        return None
    n = len(vals)
    mean = sum(vals) / n
    var = sum((v - mean) ** 2 for v in vals) / n
    return {
        "count": n,
        "min": min(vals),
        "max": max(vals),
        "mean": mean,
        "std": math.sqrt(var),
    }


def tool_detect_outliers(rows, key, threshold=2.0):
    """工具：基于标准差检测异常工况（|x-mean| > threshold*std）。"""
    st = tool_statistics(rows, key)
    if not st or st["std"] == 0:
        return []
    out = []
    for r in rows:
        v = r.get(key)
        if isinstance(v, (int, float)) and abs(v - st["mean"]) > threshold * st["std"]:
            out.append({"case": r.get("case", "?"), "value": v, "deviation": (v - st["mean"]) / st["std"]})
    return out


def tool_safety_judgement(rows, limit=1.0):
    """工具：按安全系数判据筛选不合格工况。"""
    bad = [r for r in rows if r.get("safety_factor", 99) < limit]
    return [{"case": r["case"], "safety_factor": r["safety_factor"]} for r in bad]


def tool_rank(rows, key, reverse=True, top=3):
    """工具：按指标排序取 Top-N。"""
    valid = [r for r in rows if isinstance(r.get(key), (int, float))]
    valid.sort(key=lambda r: r[key], reverse=reverse)
    return [{"case": r["case"], "value": r[key]} for r in valid[:top]]


# ============ Agent 编排层：规划 + 执行 + 汇总 ============

class SimReportAgent:
    def __init__(self, csv_path, safety_limit=1.0):
        self.csv_path = csv_path
        self.safety_limit = safety_limit
        self.trace = []          # 执行轨迹，用于展示 Agent 思考过程

    def _log(self, step, action, result_summary):
        self.trace.append({"step": step, "action": action, "result": result_summary})

    def plan(self):
        """规划：根据任务目标分解出要执行的子任务。"""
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
        """执行：按计划依次调用工具，观察结果。"""
        rows = tool_load_csv(self.csv_path)
        self._log(1, "调用 tool_load_csv", f"载入 {len(rows)} 个工况")

        stats = {k: tool_statistics(rows, k) for k in ("max_stress", "max_displacement", "safety_factor")}
        self._log(2, "调用 tool_statistics", "完成 3 项指标描述性统计")

        outliers = tool_detect_outliers(rows, "max_stress", threshold=1.8)
        self._log(3, "调用 tool_detect_outliers", f"发现 {len(outliers)} 个应力异常工况")

        unsafe = tool_safety_judgement(rows, limit=self.safety_limit)
        self._log(4, "调用 tool_safety_judgement", f"发现 {len(unsafe)} 个安全系数不达标工况")

        risk_top = tool_rank(rows, "max_stress", reverse=True, top=3)
        self._log(5, "调用 tool_rank", "识别应力最高的 3 个工况")

        return {"rows": rows, "stats": stats, "outliers": outliers, "unsafe": unsafe, "risk_top": risk_top}

    def run(self):
        self.plan()
        data = self.execute()
        self._log(6, "汇总生成报告", "整合分析结果，输出 HTML 报告")
        data["trace"] = self.trace
        return data


# ============ 报告渲染层 ============

def render_html(data, title="仿真分析报告"):
    stats = data["stats"]
    rows = data["rows"]
    n = len(rows)

    def stat_cards():
        cards = []
        labels = {
            "max_stress": ("最大应力", "MPa"),
            "max_displacement": ("最大位移", "mm"),
            "safety_factor": ("安全系数", ""),
        }
        for k, (label, unit) in labels.items():
            s = stats.get(k)
            if not s:
                continue
            cards.append(f"""
            <div class="card">
              <div class="k">{label}</div>
              <div class="v">{s['max']:.2f}<small>{unit}</small></div>
              <div class="sub">均值 {s['mean']:.2f} · 最小 {s['min']:.2f} · σ {s['std']:.2f}</div>
            </div>""")
        return "".join(cards)

    def trace_rows():
        return "".join(
            f"<tr><td>{t['step']}</td><td><b>{t['action']}</b></td><td>{t['result']}</td></tr>"
            for t in data["trace"]
        )

    def outlier_rows():
        if not data["outliers"]:
            return "<tr><td colspan='3'>未发现显著异常工况</td></tr>"
        return "".join(
            f"<tr><td>{o['case']}</td><td>{o['value']:.2f} MPa</td><td class='warn'>{o['deviation']:+.2f}σ</td></tr>"
            for o in data["outliers"]
        )

    def unsafe_rows():
        if not data["unsafe"]:
            return "<tr><td colspan='2'>全部工况满足安全系数要求</td></tr>"
        return "".join(
            f"<tr><td>{u['case']}</td><td class='warn'>{u['safety_factor']:.2f} &lt; {data.get('limit', 1.0)}</td></tr>"
            for u in data["unsafe"]
        )

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    conclusion = (
        f"本次共分析 {n} 个工况，其中 <b>{len(data['unsafe'])}</b> 个安全系数不达标，"
        f"<b>{len(data['outliers'])}</b> 个应力水平显著偏离均值。"
        + ("建议优先复核高风险工况的边界条件与网格质量。" if data["unsafe"] or data["outliers"] else "整体设计满足判据要求。")
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>{title}</title>
<style>
:root{{--bg:#f5f6f4;--ink:#16181c;--muted:#6b7280;--line:#dfe2e5;--accent:#1a7f5a;--warn:#c2410c;--panel:#fff}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,"PingFang SC","Microsoft YaHei",system-ui,sans-serif;-webkit-font-smoothing:antialiased}}
.wrap{{max-width:960px;margin:0 auto;padding:0 24px}}
header{{background:var(--ink);color:#fff;padding:38px 0 32px;margin-bottom:34px}}
header .tag{{font-size:11px;letter-spacing:.14em;color:#9fe3c4;text-transform:uppercase}}
header h1{{font-size:32px;margin:8px 0 6px;letter-spacing:-.03em}}
header .meta{{font-size:12px;color:#9aa0a6}}
section{{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:24px 26px;margin-bottom:18px}}
h2{{font-size:17px;margin:0 0 18px;padding-bottom:12px;border-bottom:1px solid var(--line)}}
.cards{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}}
.card{{background:#fafbfa;border:1px solid var(--line);border-radius:9px;padding:16px 18px}}
.card .k{{font-size:12px;color:var(--muted)}}
.card .v{{font-size:27px;font-weight:800;letter-spacing:-.03em;margin:6px 0}}
.card .v small{{font-size:12px;font-weight:500;color:var(--muted);margin-left:3px}}
.card .sub{{font-size:11px;color:var(--muted);line-height:1.6}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th,td{{text-align:left;padding:10px 12px;border-bottom:1px solid var(--line)}}
th{{font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.06em}}
.warn{{color:var(--warn);font-weight:600}}
.conclusion{{background:#eef7f2;border-left:3px solid var(--accent);border-radius:0 8px 8px 0;font-size:14px;line-height:1.8}}
footer{{text-align:center;color:var(--muted);font-size:11px;padding:20px 0 44px}}
@media(max-width:640px){{.cards{{grid-template-columns:1fr}}}}
</style></head><body>
<header><div class="wrap">
  <div class="tag">SimReport Agent · Auto-generated</div>
  <h1>{title}</h1>
  <div class="meta">生成时间 {now} · 数据源 {os.path.basename(data.get('source','仿真数据.csv'))} · 工况数 {n}</div>
</div></header>
<div class="wrap">
  <section><h2>关键指标概览</h2><div class="cards">{stat_cards()}</div></section>
  <section><h2>结论与建议</h2><div class="conclusion">{conclusion}</div></section>
  <section><h2>异常工况（应力偏离）</h2><table><tr><th>工况</th><th>最大应力</th><th>偏离度</th></tr>{outlier_rows()}</table></section>
  <section><h2>安全系数判据筛查</h2><table><tr><th>工况</th><th>安全系数</th></tr>{unsafe_rows()}</table></section>
  <section><h2>Agent 执行轨迹</h2><table><tr><th>步骤</th><th>动作</th><th>结果</th></tr>{trace_rows()}</table></section>
</div>
<footer>由 SimReport Agent 自动生成 · 纯 Python 标准库 · 无外部 API</footer>
</body></html>"""


def main():
    if len(sys.argv) < 2:
        print("用法: python3 agent.py <仿真数据.csv> [-o 输出.html]")
        print("示例: python3 agent.py examples/demo.csv")
        sys.exit(1)

    csv_path = sys.argv[1]
    out_path = "report.html"
    if "-o" in sys.argv:
        out_path = sys.argv[sys.argv.index("-o") + 1]

    agent = SimReportAgent(csv_path)
    print("[Agent] 开始执行分析任务...")
    data = agent.run()
    data["source"] = csv_path
    data["limit"] = agent.safety_limit

    for t in data["trace"]:
        print(f"  步骤{t['step']}: {t['action']} → {t['result']}")

    html = render_html(data)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"\n[Agent] 报告已生成: {os.path.abspath(out_path)}")
    print(f"[Agent] 结论: {len(data['unsafe'])} 个工况安全系数不达标，{len(data['outliers'])} 个应力异常。")


if __name__ == "__main__":
    main()
