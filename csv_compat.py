"""
脏数据兼容层 —— 把现实里"不规范的结果表"规整成工具层能用的结构化数据。

现实中的 ANSYS / Abaqus 导出表往往不是干净的示例 CSV，常见问题：
- 中文表头（最大应力 / 安全系数）或带单位（最大应力(MPa)）
- 多余列（几十列里只有几列有用）
- 列顺序被打乱
- 空行、注释行（# / // 开头）
- 千分位逗号（1,234.5）、单位后缀（185.3 MPa）、百分号（85%）
- 前后空白、全角括号、BOM

本模块只做"读取与规整"，不碰任何计算逻辑——下游拿到的仍是干净的
{case, max_stress, max_displacement, safety_factor, material?} 字典。
纯标准库实现，无第三方依赖。
"""

import csv
import math
import re

NUMERIC_FIELDS = ("max_stress", "max_displacement", "safety_factor")
CASE_FIELD = "case"
MATERIAL_FIELD = "material"
REQUIRED_FIELDS = NUMERIC_FIELDS  # case 可缺：缺失时自动编号，提高容忍度

# 字段别名表：把各种叫法归一到标准字段名。
HEADER_ALIASES = {
    "case": ("case", "casename", "caseno", "caseid", "loadcase",
             "工况", "工况编号", "工况号", "编号", "载荷工况", "名称"),
    "max_stress": ("maxstress", "stress", "stressmax", "最大应力", "应力",
                   "峰值应力", "最大应力值", "等效应力", "vonmises"),
    "max_displacement": ("maxdisplacement", "maxdisp", "displacement",
                         "最大位移", "位移", "最大变形", "变形", "位移最大值"),
    "safety_factor": ("safetyfactor", "safety", "sf",
                      "安全系数", "安全因子", "安全度"),
    "material": ("material", "mat", "材料", "牌号", "材质"),
}

_FIELD_LABELS = {
    "case": "工况编号", "max_stress": "最大应力",
    "max_displacement": "最大位移", "safety_factor": "安全系数",
}


def _norm(s):
    """表头归一：去空白、全角括号转半角、小写。"""
    s = str(s).strip().lower()
    s = s.replace("（", "(").replace("）", ")")
    return re.sub(r"\s+", "", s)


def _strip_paren(s):
    """去掉括号及其内容，如 '最大应力(mpa)' -> '最大应力'。"""
    return re.sub(r"\([^)]*\)", "", s)


def canonicalize_header(header):
    """把一个表头字符串识别成标准字段名，识别不出返回 None。"""
    h = _norm(header)
    h_base = _strip_paren(h)
    candidates = []
    for canon, aliases in HEADER_ALIASES.items():
        for a in aliases:
            na = _norm(a)
            na_base = _strip_paren(na)
            if h == na or h_base == na_base or h == na_base or h_base == na:
                candidates.append((len(na), canon))
    if candidates:
        return max(candidates)[1]
    # 兜底：表头包含别名（取最长匹配；别名至少 2 字符，避免误匹配）
    for canon, aliases in HEADER_ALIASES.items():
        for a in aliases:
            na = _strip_paren(_norm(a))
            if len(na) >= 2 and na in h_base:
                return canon
    return None


_NUM_RE = re.compile(r"[-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?")


def normalize_number(raw):
    """从 '1,234.5 MPa' / ' 185.3 ' / '85%' 之类字符串里提取数值；失败返回 None。"""
    if isinstance(raw, (int, float)):
        v = float(raw)
        return v if math.isfinite(v) else None
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    s = re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", s)  # 去千分位
    m = _NUM_RE.search(s)
    if not m:
        return None
    try:
        v = float(m.group(0))
    except ValueError:
        return None
    if not math.isfinite(v):
        return None
    if "%" in s:
        v /= 100.0
    return v


def parse_csv_text(text):
    """把任意脏 CSV 文本解析成干净的行字典列表。

    Raises:
        ValueError: 空文件、缺少必要列、数值列无法解析。
    """
    if text is None:
        raise ValueError("CSV 内容为空")
    raw_lines = str(text).replace("\uFEFF", "").splitlines()
    cleaned = []
    for ln in raw_lines:
        s = ln.strip()
        if not s or s.startswith("#") or s.startswith("//"):
            continue
        cleaned.append(ln)
    if not cleaned:
        raise ValueError("CSV 是空的（或只有空行 / 注释）")

    table = list(csv.reader(cleaned))
    if not table:
        raise ValueError("CSV 是空的")
    header = table[0]

    canon_map = {}  # 列索引 -> 标准字段名
    for i, h in enumerate(header):
        c = canonicalize_header(h)
        if c and c not in canon_map.values():
            canon_map[i] = c
    found = set(canon_map.values())
    missing = [f for f in REQUIRED_FIELDS if f not in found]
    if missing:
        names = ", ".join(_FIELD_LABELS[f] for f in missing)
        raise ValueError(
            f"缺少必要列：{names}（识别到的表头：{', '.join(header)}）"
        )

    rows = []
    for line_no, cells in enumerate(table[1:], start=2):
        if not any(c.strip() for c in cells):
            continue
        row = {}
        for i, c in canon_map.items():
            row[c] = cells[i].strip() if i < len(cells) else ""
        case_val = (row.get(CASE_FIELD) or "").strip()
        row[CASE_FIELD] = case_val or f"CASE-{len(rows) + 1}"
        for k in NUMERIC_FIELDS:
            raw = row.get(k, "")
            v = normalize_number(raw)
            if v is None:
                raise ValueError(f"第 {line_no} 行 {_FIELD_LABELS[k]} 不是有效数字：{raw!r}")
            row[k] = v
        if MATERIAL_FIELD in found:
            row[MATERIAL_FIELD] = (row.get(MATERIAL_FIELD) or "").strip()
        rows.append(row)

    if not rows:
        raise ValueError("CSV 中没有数据行")
    return rows
