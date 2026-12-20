"""
解读层（叙述层）—— 把确定性计算的事实交给大模型，生成工程解读文字。

设计原则（与方案③一致）：
- 只做「叙述」，不做「决策」：输入是 tools.py 已算好的 data 字典，输出仅是一段文字。
  数字、阈值、判据、执行轨迹全部由确定性代码产生，本模块一个都不碰。
- 可注入、零依赖：官方免密钥 SDK 只有前端 JS 版，Python CLI 不内置任何网络调用与密钥。
  调用方注入 call_llm(system, user) -> str 即可接入任意模型；未注入时返回 None（离线降级）。
- 降级优先：模型失败、超时、返回空，一律返回 None，报告照常生成，绝不让 AI 影响确定性结论。

CLI 用法：默认离线；--ai 时通过 llm_callable_from_env() 读取用户自配的
OpenAI 兼容端点（环境变量），走标准库 urllib 调用——不硬编码任何密钥。
Web 版（index.html）用 JS 走同一套 prompt 契约，调 WorkBuddy 免密钥网关实现流式解读。
"""

import json
import os
import urllib.request

# 系统提示：约束模型只解读、不编造、不重复数字表。与 Web 版 constants 保持一致。
SYSTEM_PROMPT = (
    "你是资深 CAE/有限元仿真工程师，正在为一份仿真分析报告撰写解读。"
    "严格约束：只能依据给定的事实数据，不得编造任何数字、工况、原因或结论；"
    "不得修改、重算或质疑给定数据；不得输出表格。"
    "用中文，分三段：①整体风险概要 ②异常与不达标工况的工程含义 ③下一步排查建议（按优先级）。"
    "每段简洁，总计不超过 400 字。措辞克制，用「可能」「建议」等限定词，"
    "不把推测写成定论。不要提及「事实数据」「上下文」等字样。"
)


def build_facts(data):
    """把 data 字典压成精简的事实文本——这是交给模型的唯一输入。

    只包含已算好的结论，不含原始 CSV 行，避免把大段数据塞进 prompt。
    """
    stats = data.get("stats", {})
    n = len(data.get("rows", []))
    limit = data.get("limit", 1.0)

    def s(key, label, unit):
        st = stats.get(key)
        if not st:
            return f"- {label}：无数据"
        return (f"- {label}：最大 {st['max']:.2f}{unit}，均值 {st['mean']:.2f}{unit}，"
                f"最小 {st['min']:.2f}{unit}，标准差 {st['std']:.2f}{unit}")

    lines = [f"本次分析共 {n} 个工况，安全系数判据下限 {limit}。",
             s("max_stress", "最大应力", "MPa"),
             s("max_displacement", "最大位移", "mm"),
             s("safety_factor", "安全系数", "")]

    outliers = data.get("outliers", [])
    lines.append("- 应力异常工况（|偏离|>阈值）：" +
                 ("；".join(f"{o['case']} 应力{o['value']:.2f}MPa 偏离{o['deviation']:+.2f}σ"
                            for o in outliers) if outliers else "无"))

    unsafe = data.get("unsafe", [])
    lines.append("- 安全系数不达标工况：" +
                 ("；".join(f"{u['case']} 系数{u['safety_factor']:.2f}"
                            for u in unsafe) if unsafe else "无"))

    risk = data.get("risk_top", [])
    lines.append("- 应力最高 Top 工况：" +
                 ("；".join(f"{r['case']} {r['value']:.2f}MPa" for r in risk) if risk else "无"))

    return "\n".join(lines)


def build_user_prompt(data):
    """拼装 user 消息：事实 + 明确的输出要求。"""
    return (
        "以下是仿真分析已经计算完成的结果，请据此撰写工程解读。\n\n"
        + build_facts(data)
        + "\n\n请按三段输出：整体风险概要 / 异常与不达标工况的工程含义 / 下一步排查建议。"
    )


def narrate(data, call_llm=None):
    """生成工程解读文字。

    Args:
        data: agent.run() 产出的结果字典（含 stats / outliers / unsafe / risk_top / rows / limit）。
        call_llm: 可注入的模型调用，签名 call_llm(system, user) -> str。
                  Web 版用 JS 实现同一契约；Python 调用方按需注入。
    Returns:
        str: 解读文字；None: 未注入模型 / 调用失败 / 返回空——报告照常生成。
    """
    if call_llm is None:
        return None
    try:
        text = call_llm(SYSTEM_PROMPT, build_user_prompt(data))
    except Exception:
        return None
    if text is None:
        return None
    text = str(text).strip()
    return text or None


def llm_callable_from_env(timeout=30):
    """从环境变量构造一个 OpenAI 兼容的 call_llm，供 CLI 的 --ai 使用。

    需要：
        SIMREPORT_LLM_BASE_URL  例如 https://api.example.com/v1
        SIMREPORT_LLM_API_KEY   用户自己的密钥（绝不写入代码或仓库）
        SIMREPORT_LLM_MODEL     模型 id（可选，默认 default）

    未配置完整时返回 None，CLI 自动退回离线报告。整个实现只用标准库 urllib，
    无第三方依赖、无硬编码密钥——这是与「官方 SDK 无 Python 版」约束兼容的接法。
    """
    base = os.getenv("SIMREPORT_LLM_BASE_URL", "").rstrip("/")
    key = os.getenv("SIMREPORT_LLM_API_KEY", "")
    model = os.getenv("SIMREPORT_LLM_MODEL", "default")
    if not base or not key:
        return None

    def call(system, user):
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.3,
        }
        req = urllib.request.Request(
            base + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + key,
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        return body["choices"][0]["message"]["content"]

    return call
