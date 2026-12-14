# SimReport Agent · 仿真报告自动生成

> 输入一组仿真工况数据，Agent 自动完成「任务规划 → 工具调用 → 异常发现 → 报告生成」全流程。

这是一个展示 **Agent 编排能力** 的最小可运行示例。它读取仿真正结果 CSV，自动做统计分析、异常检测、安全判据筛查，最后生成一份结构清晰、客户能直接看懂的 HTML 分析报告。整个项目**纯 Python 标准库、零外部 API**，克隆即用。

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

运行后会在当前目录生成 `report.html`，用浏览器打开即可看到完整报告。

无需 `pip install`，无需 API Key。

## 输入数据格式

CSV，每行一个工况，字段：

```csv
case,material,max_stress,max_displacement,safety_factor
CASE-01,铝合金6061,185.3,2.14,1.45
CASE-04,铝合金6061,341.6,3.87,0.78
...
```

- `case`：工况编号
- `material`：材料（用于分组背景，示例数据中作展示）
- `max_stress`：最大应力（MPa）
- `max_displacement`：最大位移（mm）
- `safety_factor`：安全系数

换成你自己的仿真数据即可复用。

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
3. **异常工况**：应力显著偏离的工况及偏离度
4. **安全判据筛查**：不达标工况清单
5. **Agent 执行轨迹**：每一步的动作与结果，过程透明

## 项目结构

```
sim-report-agent/
├── index.html            # 在线交互版（纯前端，HR 零门槛体验）
├── agent.py              # 编排层 + CLI 入口 + 自检
├── config.py             # 配置层（dataclass + 环境变量覆盖 + 校验）
├── tools.py              # 工具层（5 个纯函数，含输入校验）
├── render.py             # 渲染层（HTML 转义 + 自包含报告）
├── examples/
│   └── demo.csv          # 示例仿真数据（12 工况）
├── tests/
│   └── test_agent.py     # 18 个单元测试
├── .github/workflows/ci.yml  # 多版本 Python 自动回归
├── ARCHITECTURE.md       # 架构设计文档（分层 / 数据流 / 扩展点 / 取舍）
├── demo-report.html      # 示例生成的报告（可直接打开）
└── README.md
```

## 测试与质量

```bash
python3 -m unittest discover -s tests -v   # 18 个单元测试：正常/边界/异常/安全
python3 agent.py --selftest                # 内置冒烟自检
python3 agent.py examples/demo.csv -o report.html
SIMREPORT_SAFETY_LIMIT=1.2 python3 agent.py examples/demo.csv  # 配置化：不改代码改阈值
```

CI 会在 3 个 Python 版本上自动跑全部测试与端到端生成。工程设计细节见 `ARCHITECTURE.md`。

## 可扩展方向

- 接入真实 LLM，由模型自主决定调用哪些工具（当前为固定规划，见架构文档扩展点）
- 支持更多物理量、材料判据、行业规范
- 生成 Word / PDF 格式报告（新增平级 renderer 即可）
- 对接仿真软件后处理接口，自动读取结果文件
- 加入云图、曲线图等可视化

---

*本项目用于展示工程背景 + AI Agent 应用能力，并演示生产级工程素养（分层、测试、配置、校验、CI）。示例数据为演示用途。*
