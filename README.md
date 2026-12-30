# TraceLens · 可核验的数据分析智能体

**[下载离线演示与源码](https://github.com/1289881/tracelens-agent/archive/refs/heads/main.zip) · [在线体验](https://1289881.github.io/tracelens-agent/) · [评测报告](https://1289881.github.io/tracelens-agent/#eval) · [English](README.en.md)**

问一句「近 7 天净销售额为什么下降？」，TraceLens 会查两期数据、定位变动最大的渠道，再根据查询结果选择下钻对象。点击结论旁的 `E1`、`E2`，可以查看 SQL、绑定参数和工具返回值。

**无需安装即可试用。** 下载并解压 ZIP，双击 `docs/index.html` 即可切换四个分析案例、检查工具调用、查看评测结果。如需自定义提问，可用在线版或下方的本地服务。

![TraceLens 分析工作台，左侧为净销售额趋势，右侧为五次工具调用](assets/workspace.png)

### 一个值得追问的数字

在 30,891 笔**模拟订单**中，全店净销售额从 ¥681,257.02 下降到 ¥531,700.60。信息流广告一个渠道就少了 ¥160,792.06，为什么会超过全店 ¥149,556.42 的降额？

| 渠道 | 净销售额变动 |
| --- | ---: |
| 信息流广告 | −¥160,792.06 |
| 达人直播 | −¥14,795.82 |
| 自然搜索 | +¥13,764.06 |
| 会员社群 | +¥12,267.40 |
| **全店** | **−¥149,556.42** |

增长渠道抵消了部分损失，因此信息流广告占全店净变动的 **107.5%**。继续下钻，数码配件在该渠道减少了 ¥99,458.14。这个结果给出了下一步排查范围。要判断是投放预算、点击率还是转化率变化，还需补充曝光、点击与转化数据。

试试切换到「退款异常」。这次智能体会从美妆个护下钻到达人直播，观察查询结果如何改变后续参数。

## 如何运行

本地仅需 Python 3.12，使用标准库和内置 SQLite。Windows 可双击 `start.bat`。也可以运行以下命令。

```bash
git clone https://github.com/1289881/tracelens-agent.git
cd tracelens-agent
python -m tracelens --open
```

浏览器打开 [127.0.0.1:8765](http://127.0.0.1:8765)。命令行支持 Markdown 和完整 JSON 轨迹。

```bash
python -m tracelens "近 14 天按渠道下钻退款金额"
python -m tracelens "近 7 天订单量趋势" --json
```

| 运行方式 | 怎样规划和执行 |
| --- | --- |
| 在线示例 | 4 个按钮回放由同一 Python 引擎生成的执行记录 |
| 在线自定义提问 | 点击“开始分析”，由 Web Worker 用 [Pyodide](https://pyodide.org/en/0.27.7/) 运行 Python 与 SQLite，首次需联网加载运行时 |
| 本地默认 | 规则规划器识别有限问题，支持用户自己的 CSV，可离线运行 |
| 本地 `--model` | 支持工具调用的模型逐轮选择工具，接收聚合结果，最多 7 轮 |

### 启用模型规划

使用兼容 Chat Completions 的端点，须支持 `tools`、`tool_choice=required` 与单轮一次工具调用。以下是 PowerShell 示例。将地址和模型名改为实际配置，若服务需要密钥，请用本机密钥管理工具注入环境变量 `TRACE_API_KEY`。

```powershell
$env:TRACE_BASE_URL = "http://127.0.0.1:8000/v1"
$env:TRACE_MODEL = "your-tool-calling-model"
python -m tracelens --model --open
```

模型会收到问题与工具的聚合结果，包括分组名称和金额。使用外部服务前请确认这些数据可以发送。网页没有密钥输入框，模型接口只由本地 Python 调用。服务错误会显示失败原因，不会自动切换到规则规划。

## 智能体如何工作

```mermaid
flowchart LR
  Q[问题] --> P{规则或模型规划}
  P -->|工具和参数| G[状态及参数校验]
  G -->|拒绝并反馈| P
  G -->|执行| S[SQLite 只读工具]
  S -->|聚合结果| P
  G -->|finish| V[逐笔复算与分组对账]
  V -->|通过| A[带证据编号的结论]
  V -->|失败| B[停止]
  P -->|范围外| C[请求澄清]
```

- [规划器](tracelens/planner.py)根据当前状态限制可用工具。模型只提出动作，工具调用错误会反馈给下一轮。
- [查询工具](tracelens/tools.py)将指标和维度枚举映射到固定 SQL，分组值通过参数绑定。金额使用整数分。`drill_down` 只接受上一步实际返回的主要贡献项。
- [编排器](tracelens/agent.py)在发布前要求趋势和对账结果。报告中的数字由结构化结果生成，模型的自由文本不会进入最终结论。
- [浏览器端](docs/worker.js)运行同一份 Python 源码。修改引擎或评测集后用 `python -m evals.build` 重新生成网页资源。

## 评测与边界

```bash
python -m unittest discover -v
python -m evals.run
python -m evals.build --check
# 以下命令会调用配置的真实模型，可能产生费用
python -m evals.run --model --output model-results.json
```

[20 个固定回归用例](evals/cases.json)包含 12 个分析任务和 8 个澄清任务。断言覆盖指标、时间窗、双期金额、维度、下钻对象、证据引用和拒绝查询。[16 项自动化测试](tests/)还覆盖了本地模拟 HTTP 模型、多轮纠错、调用预算、缺失日期、重复订单及零基数。

**公开报告只统计离线规则回归。** 模拟接口用于测试工具协议。尚无真实模型准确率或真实业务收益数据。逐笔核验可以发现计算不一致，无法证明模型正确理解了提问。详见[评测方法和局限](DESIGN.md)。

### 使用自己的数据

每行代表一笔订单。UTF-8 CSV 需要以下六列，示例只展示格式，实际运行至少需要连续 14 天的订单。

```csv
order_id,date,channel,category,paid,refund
id001,2026-09-01,自然搜索,数码配件,199.00,0
id002,2026-09-01,会员社群,运动户外,299.00,30.00
```

```bash
python -m tracelens --csv orders.csv --open
```

按原订单日期归属退款。指标包括净销售额、支付金额、订单量和退款金额。支持最近 7 / 14 / 28 天对比紧邻的前一等长周期，日期以数据末日为准。最多 10 万行，渠道和品类各限 50 个值。缺少整天数据会停止分析。请将真实数据和导出的执行记录留在仓库外。
