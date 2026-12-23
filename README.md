# SimReport Agent · 仿真报告自动生成

> 计算归代码，解读归模型。输入仿真工况 CSV，确定性计算产出报告，再由 AI 生成工程解读。

这是一个展示 **Agent 编排 + AI 叙述层** 的工程示例：读取仿真结果 CSV，自动做统计分析、异常检测、安全判据筛查，生成结构化 HTML 报告；随后把**已算好的事实**交给大模型，生成一段工程解读（风险概要 / 工程含义 / 排查建议）。

**核心设计取舍**：大模型只做「叙述」，不做「决策」——所有数字、阈值、判据、执行轨迹都由确定性代码产生，模型一个都不碰。它拿到的是结论而非原始数据，只负责说人话；失败则静默降级，报告照常生成。这是高风险工程场景里对 AI 边界的刻意约束。

- **本地 CLI**：纯 Python 标准库、零依赖、克隆即用；AI 解读可选（需自配 OpenAI 兼容端点）。
- **在线 AI 版**：网页走 WorkBuddy 免密钥网关，流式生成解读，访客无需 API Key。

## 它体现了什么

FDE 的核心工作，是把「一堆原始数据」变成「客户能据此决策的结论」。这个 Agent 把这一过程自动化：

```
原始仿真数据（CSV，12 个工况）
        ↓
Agent 规划：这个任务要拆成哪几步？
        ↓
逐调用工具：统计 → 异常检测 → 判据筛查 → 排序
        ↓
观察每步结果，做出判断
        ↓
汇总生成结构化报告（含执行轨迹，过程可追溯）
```

**关键设计**：Agent 的每一步动作都记录在执行轨迹里——不是黑箱给个结论，而是让人看得见「它为什么这么说」。这正是工程场景里 AI 落地的关键：结果要可解释、可追溯。

## 快速开始

```bash
# 用内置示例数据跑一遍
python3 agent.py examples/demo.csv

# 指定输出文件名
python3 agent.py examples/demo.csv -o my-report.html
```

运行后会在当前目录生成 `report.html`，用浏览器打开即可看到完整报告。无需 `pip install`，无需 API Key。

**在线体验（推荐）**：https://simreport-ai.app.workbuddy.host/?sharecode=LXKIXXAZ37
粘贴或上传 CSV → 生成报告 → AI 自动流式追加「工程解读」。网页端走免密钥网关，访客不用配 Key。
另有纯前端版（无 AI，离线可用）：https://booth-yc.github.io/sim-report-agent/

**CLI 启用 AI 解读**（可选，需自配一个 OpenAI 兼容端点；密钥只从环境变量读，绝不写入代码）：

```bash
export SIMREPORT_LLM_BASE_URL="https://你的端点/v1"
export SIMREPORT_LLM_API_KEY="你的密钥"
export SIMREPORT_LLM_MODEL="模型id"
python3 agent.py examples/demo.csv --ai
```

未配置环境变量时 `--ai` 会自动降级为离线报告，数字与判据完全不受影响。

## 输入数据格式

标准格式（每行一个工况）：

```csv
case,material,max_stress,max_displacement,safety_factor
CASE-01,铝合金6061,185.3,2.14,1.45
CASE-04,铝合金6061,341.6,3.87,0.78
```

- `case`：工况编号
- `material`：材料（用于分组背景，示例数据中作展示）
- `max_stress`：最大应力（MPa）
- `max_displacement`：最大位移（mm）
- `safety_factor`：安全系数

**不用手动整理成上面的格式**——解析器（`csv_compat.py`）对真实软件导出中常见的"脏"格式有很高容忍度，以下情况都能直接读：

| 脏格式 | 例子 | 处理结果 |
|---|---|---|
| 中文表头 | `工况编号,最大应力,最大位移,安全系数` | 自动识别成标准字段 |
| 带单位表头 | `最大应力(MPa)`、`最大位移 mm` | 剥掉单位后识别 |
| 列乱序 / 多余列 | 温度、备注等无关列夹在中间 | 只挑需要的列，忽略其余 |
| 千分位 | `"1,234.5"` | 读作 1234.5 |
| 单位后缀 | `185.3 MPa`、`3.87mm` | 提取数字 |
| 百分号 | `85%` | 读作 0.85 |
| 科学计数法 | `1.9e0` | 读作 1.9 |
| 空行 / 注释行 / BOM | `# 说明`、`// 注释` | 自动跳过 |
| 缺少工况编号列 | 只有数值三列 | 自动编号 CASE-1、CASE-2… |

真实场景里，工程师把 ANSYS / Abaqus 导出的结果表**直接粘贴或上传**即可，省掉手工抄表这一步。字段至少要有「应力 / 位移 / 安全系数」三类（叫法随意），其余都是可选的。完整脏数据样例见 `examples/dirty_demo.csv`。

**为什么重要**：客户的数据从来不是干净的教科书表格——把"乱数据"变成"能用输入"这一步，正是 FDE 在现场真正花时间的地方。解析器把这一步产品化了。

### 从整个文件夹自动发现结果表

求解器导出的往往不是一个 CSV，而是**一整个文件夹**：里面混着二进制求解结果（`.rst`/`.rth`）、日志（`.log`/`.out`）、图片，以及真正的结果表。让客户自己翻找既慢又容易选错。

把文件夹交给工具，它会**递归扫描 → 按扩展名筛出文本类 → 内容嗅探打分 → 真解析验证 → 选出最像结果表的那张**，全程自动：

```bash
# CLI：直接传文件夹路径，自动发现结果表
python3 agent.py examples/ansys_export/ -o report.html
```

网页版更直观：把整个文件夹**拖进输入框**（或点「选择结果文件夹」），系统自动找出结果表并填好，不用手动找文件。

| 发现规则 | 说明 |
|---|---|
| 扩展名筛选 | 只看 `.csv/.txt/.dat/.tsv/.log/.out/.asc/.rpt/.tab` 文本类；跳过 `.rst/.rth/.png/.xlsx` 等二进制 |
| 内容嗅探 | 逐行找表头，认出的必需字段（应力/位移/安全系数）越多分越高；三个全中额外加分 |
| 文件名提示 | 名字含 result / stress / report / 结果 / 应力 / 汇总 的优先 |
| 真解析验证 | 候选必须能被 `csv_compat` 真正解析出行才算数，避免误把日志当结果表 |
| 找不到时 | 明确报错并提示需先导出成 CSV/TXT，不静默失败 |

**边界要说清**：工具读不了 `.rst` / `d3plot` / `binout` 这类二进制求解文件——那是求解器的内部格式，必须先在 ANSYS / LS-PrePost 里导出成表格。这个模块解决的是"从一堆导出文件里自动挑出那张表"，不是"直接解析求解器原生文件"。模拟导出目录见 `examples/ansys_export/`。

**LS-DYNA（DYNA）用户看这里**：`d3plot*`、`d3dump`、`binout` 都是二进制，直接拖文件夹会显示"没找到结果表"。按 `docs/DYNA_EXPORT_GUIDE.md` 在 LS-PrePost 里导出「最大应力」「最大位移」两条 ASCII 曲线，再用一行命令转成可读取的 CSV：

```bash
python3 dyna_to_csv.py --stress max_stress.txt --disp max_disp.txt --yield 550 -o dyna_result.csv
python3 agent.py dyna_result.csv -o report.html
```

`dyna_to_csv.py` 会自动按「屈服强度 ÷ 最大应力」算出安全系数，输出 SimReport 标准格式（对注释、表头、单位后缀、科学计数法都容忍）。

Python 与网页版共用同一套发现规则，行为一致。

## Agent 的工具集

| 工具 | 作用 |
|---|---|
| `tool_load_csv` | 载入并清洗数据 |
| `tool_statistics` | 描述性统计（均值/极值/标准差） |
| `tool_detect_outliers` | 基于标准差的异常工况识别 |
| `tool_safety_judgement` | 安全系数判据筛查 |
| `tool_rank` | 风险工况排序 |

工具层与编排层解耦——新增分析能力只需加一个 `tool_*` 函数并写进 `plan()`，符合真实 Agent 系统的扩展方式。

## 报告内容

1. **关键指标概览**：三大指标的极值、均值、标准差
2. **结论与建议**：自动生成的判断
3. **工程解读（AI 生成 · 仅供参考）**：仅 AI 可用时出现的叙述段落，含风险概要 / 工程含义 / 排查建议
4. **异常工况**：应力显著偏离的工况及偏离度
5. **安全判据筛查**：不达标工况清单
6. **Agent 执行轨迹**：每一步的动作与结果，过程透明

解读段落与其他内容物理隔离、明确标注「仅供参考」，且模型输出经过 HTML 转义。

## 项目结构

```
sim-report-agent/
├── index.html            # 在线版（确定性计算 + 免密钥 AI 流式解读）
├── agent.py              # 编排层 + CLI 入口 + 自检 + --ai
├── config.py             # 配置层（dataclass + 环境变量覆盖 + 校验）
├── tools.py              # 工具层（5 个纯函数，含输入校验）
├── csv_compat.py         # 脏数据兼容层（中文表头/乱序/千分位/单位/注释…）
├── discover.py           # 文件夹发现层（递归扫描/嗅探打分/自动挑结果表）
├── dyna_to_csv.py        # LS-DYNA 曲线→SimReport CSV 转换（自动算安全系数）
├── narrate.py            # 解读层（事实→prompt→模型文字，失败降级）
├── render.py             # 渲染层（HTML 转义 + 自包含报告 + 可选解读区块）
├── examples/
│   ├── demo.csv          # 标准示例仿真数据（12 工况）
│   ├── dirty_demo.csv    # 脏格式示例（中文表头/千分位/单位/注释）
│   └── ansys_export/     # 模拟 ANSYS 导出文件夹（混二进制/日志/干扰表+结果表）
├── tests/
│   ├── test_agent.py     # 29 个单元测试（含 11 个解读层测试）
│   ├── test_csv_compat.py # 20 个脏数据解析测试
│   ├── test_discover.py  # 10 个文件夹发现测试
│   └── test_dyna_to_csv.py # 3 个 DYNA 转换端到端测试
├── .github/workflows/ci.yml  # 多版本 Python 自动回归
├── ARCHITECTURE.md       # 架构设计文档（分层 / 数据流 / 扩展点 / 取舍）
├── docs/DYNA_EXPORT_GUIDE.md # LS-DYNA 导出操作指南
├── demo-report.html      # 示例生成的报告（可直接打开）
└── README.md
```

## 测试与质量

```bash
python3 -m unittest discover -s tests -v   # 62 个单元测试：正常/边界/异常/安全/解读层/脏数据/文件夹发现/DYNA转换
python3 agent.py --selftest                # 内置冒烟自检
python3 agent.py examples/demo.csv -o report.html          # 标准格式
python3 agent.py examples/dirty_demo.csv -o report.html    # 脏格式同样能读
python3 agent.py examples/ansys_export/ -o report.html     # 文件夹：自动发现结果表
python3 agent.py examples/demo.csv --ai    # 启用 AI 解读（未配置端点则自动降级）
SIMREPORT_SAFETY_LIMIT=1.2 python3 agent.py examples/demo.csv  # 配置化：不改代码改阈值
```

CI 会在 3 个 Python 版本上自动跑全部测试与端到端生成。工程设计细节见 `ARCHITECTURE.md`。

## 可扩展方向

- 受限规划（constrained planning）：让模型从白名单工具里选顺序与参数，输出过 schema 校验，不合法回退固定 `plan()`——模型参与调度，但判据不被绕过
- 多轮追问：对解读段落继续提问，应用层管理会话上下文
- 支持更多物理量、材料判据、行业规范
- 生成 Word / PDF 格式报告（新增平级 renderer 即可）
- 对接仿真软件后处理接口，直接读取 `.rst` 等二进制求解结果（当前发现层只处理导出的文本表格）
- 加入云图、曲线图等可视化

---

*本项目用于展示工程背景 + AI Agent 应用能力，并演示生产级工程素养（分层、测试、配置、校验、降级容灾、CI）。在线版的大模型调用与额度由 WorkBuddy 云服务提供；示例数据为演示用途。*
