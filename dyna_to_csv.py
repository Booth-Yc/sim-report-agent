"""
LS-DYNA 导出结果转换工具 —— 把 LS-PrePost 导出的「最大应力/最大位移-时间曲线」
变成 SimReport 能直接读取的标准 CSV 结果表。

为什么需要这一步：
    LS-DYNA 的原生结果（d3plot / binout / d3dump）是二进制，SimReport 只认文本结果表。
    在 LS-PrePost 里把「全模型最大 von Mises 应力-时间」「全模型最大合位移-时间」
    两条曲线用 ASCII 导出后，本工具负责：
      1. 宽容解析曲线（注释、表头、逗号/空格/制表符、科学计数法、单位后缀都吃）
      2. 按时间步一一配对，每行 = 一个时间步（一个 d3plot 状态）
      3. 用「屈服强度 ÷ 最大应力」自动算出安全系数（SimReport 的必需列之一）
      4. 输出 SimReport 的自动发现层能识别的标准 CSV

用法（大白话）：
    python3 dyna_to_csv.py --stress max_stress.txt --disp max_disp.txt --yield 550 -o dyna_result.csv
    然后把这个 dyna_result.csv 拖进 SimReport 网页即可。

也可以只喂一条应力曲线（没有位移时位移填 0）：
    python3 dyna_to_csv.py --stress max_stress.txt --yield 550 -o dyna_result.csv

纯标准库实现，无第三方依赖。
"""

import argparse
import csv
import math
import os
import re

from csv_compat import normalize_number

# 一行里提取所有数字（含科学计数法、千分位、单位后缀）
_NUM_TOKEN = re.compile(r"[-+]?\d[\d,]*(?:\.\d*)?(?:[eE][-+]?\d+)?\s*(?:[a-zA-Z%°/]*)\s*")


def parse_curve(path):
    """读一条 LS-PrePost ASCII 曲线，返回 [(time, value), ...]。

    容错规则：
    - 跳过空行、注释行（# / $ / // / * 开头，$ 是 LS-DYNA 关键字文件常见注释）
    - 一行里有 >=2 个数值时：第一个当时间，其余里取最大值当"峰值"
      （因为我们要的是"全模型最大应力/位移"，取最大最稳；单值列同样正确）
    - 一行只有 1 个数值时：时间用行序，值用它
    """
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        raw = f.read()
    points = []
    for line_no, line in enumerate(raw.splitlines(), start=1):
        s = line.strip()
        if not s or s[0] in "#$/*":
            continue
        nums = []
        for m in _NUM_TOKEN.finditer(s):
            v = normalize_number(m.group(0))
            if v is not None and math.isfinite(v):
                nums.append(v)
        if not nums:
            continue
        if len(nums) == 1:
            points.append((float(line_no), nums[0]))
        else:
            points.append((nums[0], max(nums[1:])))
    return points


def build_rows(stress_points, disp_points, yield_mpa, material="钢"):
    """把应力/位移两条峰値曲线配成 SimReport 的行字典列表。

    安全系数 = 屈服强度 ÷ 最大应力（应力<=0 时给一个安全的大数，不误报危险）。
    """
    if not stress_points:
        raise ValueError("应力曲线里没有读到数值，请确认导出的是 ASCII/文本曲线")
    yield_mpa = float(yield_mpa)
    if yield_mpa <= 0:
        raise ValueError("屈服强度必须 > 0（钢材一般 235~550 MPa）")

    n = max(len(stress_points), len(disp_points))
    rows = []
    for i in range(n):
        t, stress = stress_points[min(i, len(stress_points) - 1)]
        disp = disp_points[min(i, len(disp_points) - 1)][1] if disp_points else 0.0
        sf = round(yield_mpa / stress, 3) if stress > 0 else 999.0
        rows.append({
            "case": f"T={t:g}s" if t is not None else f"STEP-{i + 1}",
            "material": material,
            "max_stress": round(stress, 4),
            "max_displacement": round(disp, 4),
            "safety_factor": sf,
        })
    return rows


def write_csv(rows, out_path):
    """写出带中文表头的标准结果表（SimReport 的 csv_compat 能直接认）。"""
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["工况", "材料", "最大应力(MPa)", "最大位移(mm)", "安全系数"])
        for r in rows:
            w.writerow([r["case"], r["material"], r["max_stress"],
                        r["max_displacement"], r["safety_factor"]])
    return out_path


def main(argv=None):
    p = argparse.ArgumentParser(description="LS-DYNA 曲线 → SimReport 结果表")
    p.add_argument("--stress", required=True, help="LS-PrePost 导出的最大应力曲线文件")
    p.add_argument("--disp", help="LS-PrePost 导出的最大位移曲线文件（可省略）")
    p.add_argument("--yield", dest="yield_mpa", type=float, default=550.0,
                   help="材料屈服强度 MPa，默认 550（这份水下管道模型钢材实测 550）")
    p.add_argument("--material", default="钢", help="材料名，默认「钢」")
    p.add_argument("-o", "--output", default="dyna_result.csv", help="输出 CSV 路径")
    args = p.parse_args(argv)

    stress = parse_curve(args.stress)
    disp = parse_curve(args.disp) if args.disp else []
    rows = build_rows(stress, disp, args.yield_mpa, args.material)
    out = write_csv(rows, args.output)
    print(f"[dyna_to_csv] 读取 {len(stress)} 个应力点、{len(disp)} 个位移点 "
          f"→ 生成 {len(rows)} 行结果：{out}")
    print(f"[dyna_to_csv] 安全系数按屈服强度 {args.yield_mpa:g} MPa 计算；"
          f"现在把这个 CSV 拖进 SimReport 即可。")
    return out


if __name__ == "__main__":
    main()
