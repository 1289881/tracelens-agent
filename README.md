# TraceLens · 电商经营分析与订单助手

**[智能对话](https://1289881.github.io/tracelens-agent/#assistant) · [分析工作台](https://1289881.github.io/tracelens-agent/) · [评测报告](https://1289881.github.io/tracelens-agent/#eval) · [下载 ZIP](https://github.com/1289881/tracelens-agent/archive/refs/heads/main.zip) · [English](README.en.md)**

一笔退款，涉及三种不同的证据。订单系统记录处理进度，业务手册说明到账时效，超出权限的操作交给人工。TraceLens 把这些步骤放进同一段对话，并保留每步的参数与返回结果。

**立即试用**　在「智能对话」依次输入 `查询订单 TL1002` → `退款进度呢？` → `退款多久到账？` → `转人工处理`。打开工单中心，模拟接单并回复。在线版只在当前网页处理模拟数据，本地版支持两个浏览器分别扮演客户和客服。

![订单追问与知识库引用](assets/conversation.png)

| 能力 | 实现与边界 |
| --- | --- |
| 多轮对话 | [会话路由](tracelens/desk.py)保留分析指标、时间窗口、主要分组和订单编号。可选 [LangGraph](tracelens/workflow.py) 执行六条分支 |
| 知识库 | 支持导入 Markdown 和 TXT，按片段检索。默认展示原文，开启模型时使用[带引用校验的 RAG](tracelens/rag.py) |
| 订单工具 | 演示账号可查询 TL1001、TL1002、TL1003，支持详情、物流、退款进度。订单金额来自模拟数据，物流状态为演示记录 |
| 人工转接 | [SQLite 工单](tracelens/support.py)提供摘要、去重、接单、回复和进度查询。未连接外部客服平台 |
| 评测 | 33 项自动化测试、20 个分析回归用例、10 组多轮对话。下方列出复现命令 |

## 从经营问题追到 SQL

问一句「近 7 天净销售额为什么下降？」，TraceLens 会查两期数据、定位变动最大的渠道，再根据查询结果选择下钻对象。点击结论旁的 `E1`、`E2`，可以查看 SQL、绑定参数和工具返回值。

下载并解压 ZIP，双击 `docs/index.html` 可离线回放 4 个分析案例及 3 组多轮对话。自由提问、导入文档和接单需要在线版或本地服务。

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

### 在本地体验多轮对话和人工接单

1. 打开「智能对话」，先问「近 7 天净销售额趋势」，再问「哪个渠道影响最大」「这个渠道里哪个品类影响最大」。右侧可查看补全后的问题与本轮工具调用。
2. 点击「知识库」导入 UTF-8 编码的 `.md` 或 `.txt`，每份不超过 20,000 字符，最多 5 份。新对话清空上下文，保留本会话的上传文档和工单。
3. 客户点击「转人工」。另开隐私窗口访问同一个本地地址，进入「智能对话 → 工单中心」，输入启动终端显示的客服口令，接单并回复。客户刷新工单面板或输入「查看工单进度」。
4. 默认工单只在本次进程中保留。可用 `python -m tracelens --tickets tickets.sqlite --open` 保存至磁盘。重启后客服可查历史单，原客户会话不会自动恢复。仅限本机演示，请勿用于真实客户数据。

可选 LangGraph 运行方式如下。默认模式使用同一组 Python 处理函数，浏览器运行不依赖 LangGraph。

```bash
python -m pip install -r requirements-graph.txt
python -m tracelens --graph --open
```

### 启用模型规划

使用兼容 Chat Completions 的端点，须支持 `tools`、`tool_choice=required` 与单轮一次工具调用。以下是 PowerShell 示例。将地址和模型名改为实际配置，若服务需要密钥，请用本机密钥管理工具注入环境变量 `TRACE_API_KEY`。

```powershell
$env:TRACE_BASE_URL = "http://127.0.0.1:8000/v1"
$env:TRACE_MODEL = "your-tool-calling-model"
python -m tracelens --model --open
```

模型会收到分析问题和聚合结果，知识问答会发送问题及最多 3 个检索片段，可能包含你导入的文本。使用前请确认这些内容可以发给指定服务。模型接口只由本地 Python 调用，服务异常会停止作答。订单权限与工单写入由本地程序控制。可同时启用 `--graph --model`。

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
python -m evals.dialogues
python -m evals.build --check
# 以下命令会调用配置的真实模型，可能产生费用
python -m evals.run --model --output model-results.json
python -m evals.dialogues --model
```

[20 个固定回归用例](evals/cases.json)包含 12 个分析任务和 8 个澄清任务。[10 组对话评测](evals/dialogues.py)检查保留或更换上下文、追问、检索、拒绝越权和工单去重。[33 项自动化测试](tests/)还覆盖了模拟 HTTP 模型、引用核验、会话隔离和工单状态转换。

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

按原订单日期归属退款。指标包括净销售额、支付金额、订单量和退款金额。支持最近 7 / 14 / 28 天对比前一等长周期，日期以数据末日为准。最多 10 万行，渠道和品类各限 50 个值。缺少整天数据会停止分析。自定义 CSV 不含账号归属或履约记录，禁用单笔订单工具。请将真实数据和导出的执行记录留在仓库外。
