# LS-DYNA（DYNA）导出文件 → SimReport 操作指南

## 为什么直接拖文件夹会显示"没有数据"

LS-DYNA 算完输出的是一整个文件夹，例如这份 `dyna教学/`：

- `d3plot`、`d3plot01`~`d3plot35`（每个 67MB）、`d3dump01`（421MB）、`binout`、`d3thdt`
  —— **真正的节点级结果**（应力、位移、速度、应变全在里面），但它们是**二进制文件**（求解器的专用内部格式，不是文本表格）。
- `d3hsp`、`messag`、`status.out`、`*.k`、`*.inc` —— 求解日志、耗时统计、模型定义。
- `*.STEP`、`*.hm`、`*.SLDPRT`、`movie_*.mp4` —— CAD 模型与动画。

SimReport **只认文本结果表**（CSV/TXT 里带「最大应力 / 最大位移 / 安全系数」这几列）。它不会去解析 `d3plot` 这种二进制，所以扫完 76 个文件后判定"没找到结果表"。这不是数据不存在，而是**格式需要先导出一次**——和 ANSYS 的 `.rst` 是同一回事。

**一句话**：用 LS-PrePost 把 `d3plot` 里的「最大应力」「最大位移」导成两条文本曲线，再用本项目的 `dyna_to_csv.py` 一键转成 SimReport 能读的 CSV。

---

## 第一步：在 LS-PrePost 里打开结果

1. 打开 **LS-PrePost**（LS-DYNA 自带，免费，无需授权；这份文件是 2024 R2 / 4.11 生成的）。
2. 菜单 `File → Open → Binary Plot`，选 `shuixiaguandao/d3plot`（或 `xiezhuang/d3plot`）。
   - 只要选中 `d3plot` 这一个文件，程序会自动把 `d3plot01`~`d3plot35` 全部 35 个时间步都读进来。
   - 两个子文件夹是两个不同的仿真算例（水下管道 / 斜桩），分开做。

## 第二步：导出「全模型最大 von Mises 应力」曲线

目标是得到一条"每个时间步 → 全模型最大等效应力"的两列曲线：

1. 菜单 `FEM → Post → Fringe Component`（右侧快捷图标也行），选 `Stress → von mises stress`（等效应力），点 `Apply`，先确认云图正常显示。
2. 菜单 `History → Element → von mises stress`（在元件历史里选等效应力）。
3. 在分量列表下方找 `Value: Elm`，把它从默认的 `Elm`（某个单元）切到 **`Max`**（最大值）——这一步是关键，让它输出"每个时刻全模型最大值"而不是某个固定单元。
4. 选 `All` / 全部 part，点 `Plot` 画出"最大应力-时间"曲线。
5. 在曲线窗口点 **`ASCII`** 按钮，保存成 `max_stress.txt`（两列：时间、应力）。

> 补充：菜单 `Misc → Model Info → Summary Min and Max` 能以表格列出每个物理量的最大/最小值及其出现的状态，可用于人工核对峰值。

## 第三步：导出「全模型最大合位移」曲线

同样的方法再做一次位移：

1. `FEM → Post → Fringe Component` → `Ndv → result displacement`（合位移），`Apply`。
2. `History → Nodal → result displacement`，把 `Value: Node` 切到 **`Max`**。
3. 选全部节点/part，点 `Plot` → 点 **`ASCII`**，保存成 `max_disp.txt`。

## 第四步：一键转成 SimReport 能读的 CSV

在本项目目录运行：

```bash
python3 dyna_to_csv.py --stress max_stress.txt --disp max_disp.txt --yield 550 -o dyna_result.csv
```

- `--yield 550`：材料屈服强度，单位 MPa。**这份水下管道模型主体是钢材，实测 `yield = 5.50E+08` Pa = 550 MPa**（在 `d3hsp` 里查到）。斜桩那套模型材料不同，按实际材料改这个数。
- 安全系数 = 屈服强度 ÷ 最大应力，脚本自动算好，不用你手算。
- 没有位移曲线时，可省略 `--disp`（位移列填 0）。
- 转换工具对注释、表头、逗号/空格/制表符、科学计数法、单位后缀都容忍，LS-PrePost 各版本导出的 ASCII 基本都能直接吃。

生成的 `dyna_result.csv` 长这样（每行 = 一个时间步，也就是一个 d3plot 状态）：

```csv
工况,材料,最大应力(MPa),最大位移(mm),安全系数
T=0s,钢,185.3,2.14,2.968
T=0.001s,钢,312.6,3.87,1.759
T=0.003s,钢,560.2,7.91,0.982
```

## 第五步：拖进 SimReport

把 `dyna_result.csv` 拖进 SimReport 网页（或命令行 `python3 agent.py dyna_result.csv`），就能自动算出：
- 三大指标统计（应力/位移/安全系数的极值、均值、标准差）
- 应力异常的时间步
- 安全系数不达标的时间步（上面示例 `T=0.003s` 的 0.982 < 1，会被标红）
- 风险排序 + 执行轨迹

---

## 常见问题

**Q：为什么不能直接解析 d3plot？**
A：`d3plot` 是 LS-DYNA 的二进制专有格式（含 Fortran 记录块、按状态分块、可能压缩），完整解析需要专门的库且容易随版本变化。用 LS-PrePost 导出是官方、可靠、可复现的做法。

**Q：我只有 `d3hsp`，没有导出曲线行不行？**
A：`d3hsp` 里是能量、时间步、全局速度历史（这份有 402 组），没有节点应力/位移的最大值，算不了安全系数。要做强度/安全评估，还是得按上面步骤从 `d3plot` 导出应力与位移。

**Q：单位不一致怎么办？**
A：SimReport 只做数字统计，不换算单位。请保证应力用 MPa、位移用 mm、屈服强度用 MPa 三者一致（LS-DYNA 模型常用 mm-ms-kg-ton 或 m-s-kg 单位制，注意应力 Pa 与 MPa 差 10⁶ 倍）。`--yield` 填的屈服强度单位要和应力曲线一致。

**Q：两个子文件夹要分别做吗？**
A：是的，`shuixiaguandao` 和 `xiezhuang` 是两个独立算例，分别导出各自的 `d3plot`、各自生成一份 CSV、各出一份报告。
