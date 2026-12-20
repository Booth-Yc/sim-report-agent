"""
文件夹发现层 —— 从 ANSYS / Abaqus 导出的结果文件夹里自动找出"结果表"。

现实场景：求解器导出的是一个文件夹，里面混着二进制求解结果（.rst/.rth）、
日志（.log/.out）、图片、以及真正的结果表（.csv/.txt/.dat）。让客户自己
翻找既慢又容易选错。本模块递归扫描文件夹，按"扩展名 + 内容嗅探"给每个
候选文件打分，选出最像结果表的那张，交给 csv_compat 解析。

设计边界（重要）：
- 只读文本类表格，不解析 .rst / .rth 等二进制求解结果（那需要求解器后处理导出）。
- 嗅探与解析复用 csv_compat 的字段别名与容忍规则，避免两套逻辑分叉。
- 找不到时给出清晰提示，而不是静默失败。

纯标准库实现。与 index.html 里的 JS 版发现逻辑共用同一套规则。
"""

import os

from csv_compat import canonicalize_header, parse_csv_text

# 文本类候选扩展名（结果表常见后缀）
TEXT_EXTENSIONS = (".csv", ".txt", ".dat", ".tsv", ".log", ".out", ".asc", ".rpt", ".tab")
# 明确排除的二进制 / 无关文件
SKIP_EXTENSIONS = (
    ".rst", ".rth", ".rmg", ".rdst", ".db", ".bin", ".ansys", ".xlsx", ".xls",
    ".png", ".jpg", ".jpeg", ".bmp", ".gif", ".pdf", ".zip", ".gz", ".7z",
)
# 嗅探时最多读取的字符数（避免大文件拖慢）
SNIFF_LIMIT = 64 * 1024
# 文件名里出现这些词，额外加分（结果表通常这么命名）
NAME_HINTS = ("result", "stress", "report", "summary", "结果", "应力", "汇总")

# 三个必需语义字段（与 csv_compat.REQUIRED_FIELDS 一致）
REQUIRED_FIELDS = ("max_stress", "max_displacement", "safety_factor")


def sniff_score(text):
    """给一段文本打分：它有多像一张仿真结果表。

    返回 (score, matched_fields)。score 越高越像；matched_fields 是识别出的标准字段名。
    规则：读前若干行，逐行当一个"可能的表头"，看能认出几个必需字段。
    """
    if not text:
        return 0, []
    sample = text[:SNIFF_LIMIT]
    lines = sample.splitlines()[:40]
    best_fields = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            continue
        # 用 csv 的逗号切分（结果表基本都是逗号/制表符分隔）
        cells = [c.strip() for c in stripped.replace("\t", ",").split(",")]
        found = set()
        for c in cells:
            canon = canonicalize_header(c)
            if canon:
                found.add(canon)
        if len(found) > len(best_fields):
            best_fields = list(found)
    # 认出的必需字段越多分越高；三个全中给一个基础满分
    hit = len([f for f in best_fields if f in REQUIRED_FIELDS])
    score = hit * 100
    if hit == len(REQUIRED_FIELDS):
        score += 500  # 强信号：三列必需字段全在同一行表头里
    return score, best_fields


def _read_text(path):
    """按 utf-8 → gbk 顺序尝试读取文本，失败返回 None。"""
    for enc in ("utf-8-sig", "gbk", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as f:
                return f.read(SNIFF_LIMIT + 1)
        except (UnicodeDecodeError, OSError):
            continue
    return None


def discover_result_file(folder_path):
    """递归扫描文件夹，返回最像结果表的文件信息。

    Returns:
        dict: {path, name, text, rows, score, fields, scanned, candidates}
              rows 已是用 csv_compat 解析好的干净数据行。
    Raises:
        ValueError: 路径不存在 / 没有找到可解析的结果表。
    """
    if not os.path.exists(folder_path):
        raise ValueError(f"路径不存在：{folder_path}")

    # 单文件直接当候选处理
    if os.path.isfile(folder_path):
        candidates = [_try_candidate(folder_path)]
        candidates = [c for c in candidates if c]
        if not candidates:
            raise ValueError(f"这个文件里没识别到仿真结果表：{folder_path}")
        best = max(candidates, key=lambda c: c["score"])
        best.update(scanned=1, candidates=candidates)
        return best

    if not os.path.isdir(folder_path):
        raise ValueError(f"路径既不是文件也不是文件夹：{folder_path}")

    candidates = []
    scanned = 0
    for root, _dirs, files in os.walk(folder_path):
        for name in files:
            ext = os.path.splitext(name)[1].lower()
            if ext in SKIP_EXTENSIONS:
                continue
            if ext not in TEXT_EXTENSIONS:
                continue
            scanned += 1
            full = os.path.join(root, name)
            c = _try_candidate(full)
            if c:
                candidates.append(c)

    if not candidates:
        raise ValueError(
            f"在文件夹里没找到可解析的结果表（扫描了 {scanned} 个文本类文件）。"
            "请确认结果已导出为 CSV/TXT/DAT 表格；.rst 等二进制求解文件无法直接读取。"
        )

    # 文件名提示加分：结果表常叫 result/report/stress/汇总 之类
    for c in candidates:
        low = c["name"].lower()
        if any(h in low for h in NAME_HINTS):
            c["score"] += 200
    best = max(candidates, key=lambda c: c["score"])
    candidates.sort(key=lambda c: c["score"], reverse=True)
    best.update(scanned=scanned, candidates=candidates)
    return best


def _try_candidate(path):
    """尝试把一个文件当作结果表：嗅探 + 真解析。成功返回信息字典，失败返回 None。"""
    text = _read_text(path)
    if not text:
        return None
    score, fields = sniff_score(text)
    if score < 100:  # 至少要认出 1 个必需字段，才值得尝试解析
        return None
    try:
        rows = parse_csv_text(text)
    except ValueError:
        return None
    return {
        "path": path,
        "name": os.path.basename(path),
        "text": text,
        "rows": rows,
        "score": score,
        "fields": fields,
    }
