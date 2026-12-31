# TraceLens · Conversational commerce analytics and order support

[Try a conversation](https://1289881.github.io/tracelens-agent/#assistant) with the demo account. Ask `查询订单 TL1002`, then `退款进度呢？`, then `退款多久到账？`. The conversation carries the order ID forward, retrieves refund status and cites a policy passage. Request `转人工处理` to open a ticket. Browser tickets simulate both roles locally. No external customer service or shipping provider is contacted.

![Conversational order lookup and evidence](assets/conversation.png)

[Download demo + source](https://github.com/1289881/tracelens-agent/archive/refs/heads/main.zip) · [Online demo](https://1289881.github.io/tracelens-agent/) · [Regression results](https://1289881.github.io/tracelens-agent/#eval) · [中文](README.md)

Unzip the download and open `docs/index.html` to replay four analyses and three conversations offline. For new questions, use the online demo or the Python server. The local ticket queue supports separate customer and staff windows. The staff code is printed on startup. Use `--tickets tickets.sqlite` to persist tickets.

Install `requirements-graph.txt` and pass `--graph` to route conversations via LangGraph. The default implementation needs no additional packages. Local retrieval uses BM25 and sparse TF-IDF cosine ranking over Markdown and text. In model mode up to three retrieved passages are sent to the configured service for grounded generation. Do not upload sensitive documents.

TraceLens investigates a change in commerce metrics with a bounded tool-calling loop. Each finding links to the SQL query, bound parameters and aggregated observation that produced it. The UI and reports are in Chinese.

In a reproducible dataset of **30,891 synthetic orders**, seven-day net sales fall 21.95%. One channel accounts for 107.5% of the net decline because growth elsewhere offsets part of the loss. The agent uses that channel's observed name to drill into product categories. This is an accounting decomposition. A causal diagnosis would require other data.

![Analysis workspace and execution trace](assets/workspace.png)

## Run locally

Use Python 3.12 with SQLite. No third-party Python packages are required.

```bash
python -m tracelens --open
python -m tracelens "Compare net revenue by category for the last 14 days" --json
python -m unittest discover -v
python -m evals.run
python -m evals.dialogues
```

The demo buttons replay recorded runs. Submitting a question starts the same Python engine in a browser worker via Pyodide. Both use a limited rule-based planner. The optional local `--model` mode connects to a tool-capable Chat Completions endpoint. Set `TRACE_BASE_URL` to its base URL including the API version, `TRACE_MODEL` to the model name and `TRACE_API_KEY` if required. Model requests include the question and aggregate observations, including segment names. Only use approved datasets.

## Engineering choices

- [Planning](tracelens/planner.py) exposes only valid next actions. Invalid arguments return an observation for repair within a seven-turn budget.
- [Tools](tracelens/tools.py) query a read-only in-memory database through fixed SQL templates. Amounts use integer cents.
- [Reporting](tracelens/agent.py) checks daily aggregates against raw rows and reconciles both levels of grouped totals. The renderer cites observations and never copies model-generated numbers.
- [Evaluation](evals/run.py) checks offline regression cases. HTTP tests simulate the model protocol. No live model score is claimed. Run `python -m evals.run --model` to measure a configured provider. This sends requests and may incur costs.

The supported scope is one metric at a time across consecutive 7-, 14- or 28-day windows, grouped by channel or category. The [CSV schema](README.md#使用自己的数据) requires one row per order and continuous daily coverage.
