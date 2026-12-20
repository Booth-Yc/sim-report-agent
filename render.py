"""
报告渲染层 —— 把分析结果渲染为自包含的 HTML 报告。

工程实践要点：
- 渲染与计算分离：本模块只负责展示，不做任何分析计算
- 所有动态文本都做 HTML 转义，避免数据里的特殊字符破坏结构（XSS 防护意识）
- 输出为单文件 HTML，无外部资源依赖，客户拿到即可离线打开
"""

import datetime
import html


def _e(value):
    """HTML 转义：用户输入的数据可能含 < > & 等字符。"""
    return html.escape(str(value), quote=False)


def _f2(n):
    return f"{n:.2f}"


def render_html(data, title="仿真分析报告", narration=None):
    """把 data 渲染为完整 HTML 文档字符串。

    narration: 可选的大模型工程解读文字。仅在提供且非空时渲染「工程解读」区块；
               AI 未接入或失败时传 None，报告其余部分完全不变（降级设计）。
    """
    stats = data["stats"]
    n = len(data["rows"])
    limit = data.get("limit", 1.0)

    labels = (
        ("max_stress", "最大应力", "MPa"),
        ("max_displacement", "最大位移", "mm"),
        ("safety_factor", "安全系数", ""),
    )
    stat_cards = []
    for key, label, unit in labels:
        s = stats.get(key)
        if not s:
            continue
        stat_cards.append(
            f'<div class="card"><div class="k">{label}</div>'
            f'<div class="v">{_f2(s["max"])}<small>{unit}</small></div>'
            f'<div class="sub">均值 {_f2(s["mean"])} · 最小 {_f2(s["min"])} · σ {_f2(s["std"])}</div></div>'
        )

    trace_rows = "".join(
        f"<tr><td>{t['step']}</td><td><b>{_e(t['action'])}</b></td><td>{_e(t['result'])}</td></tr>"
        for t in data.get("trace", [])
    )
    outlier_rows = "".join(
        f"<tr><td>{_e(o['case'])}</td><td>{_f2(o['value'])} MPa</td>"
        f"<td class='warn'>{o['deviation']:+.2f}σ</td></tr>"
        for o in data["outliers"]
    ) or "<tr><td colspan='3'>未发现显著异常工况</td></tr>"
    unsafe_rows = "".join(
        f"<tr><td>{_e(u['case'])}</td><td class='warn'>{_f2(u['safety_factor'])} &lt; {_f2(limit)}</td></tr>"
        for u in data["unsafe"]
    ) or "<tr><td colspan='2'>全部工况满足安全系数要求</td></tr>"

    conclusion = (
        f"本次共分析 {n} 个工况，其中 <b>{len(data['unsafe'])}</b> 个安全系数不达标，"
        f"<b>{len(data['outliers'])}</b> 个应力水平显著偏离均值。"
    ) + (
        "建议优先复核高风险工况的边界条件与网格质量。"
        if data["unsafe"] or data["outliers"] else "整体设计满足判据要求。"
    )

    # 工程解读区块：只渲染非空文字，且做 HTML 转义（模型输出不可信）
    narration_html = ""
    if narration:
        paras = "".join(
            f"<p>{_e(p.strip())}</p>" for p in str(narration).split("\n") if p.strip()
        )
        narration_html = (
            '<section><h2>工程解读（AI 生成 · 仅供参考）</h2>'
            f'<div class="narration">{paras}</div></section>'
        )

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>{_e(title)}</title>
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
.narration{{background:#f7f8fc;border:1px solid #e4e7f2;border-left:3px solid #5566c4;border-radius:0 9px 9px 0;font-size:13.5px;line-height:1.9;color:#374151}}
.narration p{{margin:0 0 10px}}
.narration p:last-child{{margin-bottom:0}}
.narration-note{{display:block;margin-top:12px;font-size:11px;color:#8a90a0}}
footer{{text-align:center;color:var(--muted);font-size:11px;padding:20px 0 44px}}
@media(max-width:640px){{.cards{{grid-template-columns:1fr}}}}
</style></head><body>
<header><div class="wrap">
  <div class="tag">SimReport Agent · Auto-generated</div>
  <h1>{_e(title)}</h1>
  <div class="meta">生成时间 {now} · 数据源 {_e(data.get('source', '仿真数据.csv'))} · 工况数 {n}</div>
</div></header>
<div class="wrap">
  <section><h2>关键指标概览</h2><div class="cards">{"".join(stat_cards)}</div></section>
  <section><h2>结论与建议</h2><div class="conclusion">{conclusion}</div></section>
  {narration_html}
  <section><h2>异常工况（应力偏离）</h2><table><tr><th>工况</th><th>最大应力</th><th>偏离度</th></tr>{outlier_rows}</table></section>
  <section><h2>安全系数判据筛查</h2><table><tr><th>工况</th><th>安全系数</th></tr>{unsafe_rows}</table></section>
  <section><h2>Agent 执行轨迹</h2><table><tr><th>步骤</th><th>动作</th><th>结果</th></tr>{trace_rows}</table></section>
</div>
<footer>由 SimReport Agent 自动生成 · 纯 Python 标准库 · 无外部 API</footer>
</body></html>"""
