"""
工具层 —— Agent 可调用的原子能力，从原 agent.py 抽出。

工程实践要点：
- 工具函数保持纯函数（相同输入必然相同输出，无副作用），这是可测试性的基础
- 每个工具都做输入校验，非法输入抛出明确的 ValueError 而不是静默产生错误结果
- 工具层与编排层解耦：新增分析能力只需新增一个 tool_* 函数
"""

import csv
import math
import statistics

from config import AnalysisConfig

NUMERIC_KEYS = ("max_stress", "max_displacement", "safety_factor")


def tool_load_csv(path, config=None):
    """读取仿真结果 CSV，并做结构校验与数值清洗。"""
    cfg = config or AnalysisConfig()
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames is None:
                raise ValueError("CSV 文件为空或缺少表头")
            headers = [h.strip() for h in reader.fieldnames]
            missing = [k for k in cfg.required_columns if k not in headers]
            if missing:
                raise ValueError(f"CSV 缺少必要列：{missing}（实际表头：{headers}）")
            rows = []
            for line_no, raw in enumerate(reader, start=2):
                row = {k.strip(): v for k, v in raw.items() if k is not None}
                for k in NUMERIC_KEYS:
                    val = (row.get(k) or "").strip()
                    if val == "":
                        raise ValueError(f"第 {line_no} 行 {k} 为空")
                    try:
                        row[k] = float(val)
                    except ValueError:
                        raise ValueError(f"第 {line_no} 行 {k} 不是数字：{val!r}") from None
                row[cfg.case_key] = (row.get(cfg.case_key) or f"CASE-{line_no-1}").strip()
                rows.append(row)
    except FileNotFoundError:
        raise ValueError(f"CSV 文件不存在：{path}") from None

    if not rows:
        raise ValueError("CSV 中没有任何数据行")
    return rows


def tool_statistics(rows, key):
    """对某指标做描述性统计。空数据返回 None，便于上层优雅降级。"""
    vals = [r[key] for r in rows if isinstance(r.get(key), (int, float)) and math.isfinite(r[key])]
    if not vals:
        return None
    return {
        "count": len(vals),
        "min": min(vals),
        "max": max(vals),
        "mean": statistics.fmean(vals),
        "std": statistics.pstdev(vals) if len(vals) > 1 else 0.0,
    }


def tool_detect_outliers(rows, key, threshold=1.8):
    """基于标准差检测异常工况（|x-mean| > threshold*std）。"""
    st = tool_statistics(rows, key)
    if not st or st["std"] == 0:
        return []
    result = []
    for r in rows:
        v = r.get(key)
        if isinstance(v, (int, float)) and math.isfinite(v):
            dev = (v - st["mean"]) / st["std"]
            if abs(dev) > threshold:
                result.append({"case": r.get("case", "?"), "value": v, "deviation": dev})
    return result


def tool_safety_judgement(rows, limit=1.0, key="safety_factor"):
    """按安全系数判据筛选不达标工况。"""
    return [
        {"case": r["case"], "safety_factor": r[key]}
        for r in rows
        if isinstance(r.get(key), (int, float)) and r[key] < limit
    ]


def tool_rank(rows, key, top=3, descending=True):
    """按指标排序取 Top-N。使用 copy 排序，不修改入参。"""
    valid = [r for r in rows if isinstance(r.get(key), (int, float)) and math.isfinite(r[key])]
    valid.sort(key=lambda r: r[key], reverse=descending)
    return [{"case": r["case"], "value": r[key]} for r in valid[:top]]
