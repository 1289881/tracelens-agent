"""Orchestration, execution budget and grounded narration."""
from .tools import Analysis, Rejected, InsufficientData, Inconsistent
from .planner import RulePlanner, ProviderError, REASONS, validate

MAX_TURNS = 7


def available(data):
    if not data:
        return ["compare", "clarify"]
    tools = []
    if "breakdown" not in data:
        tools.append("breakdown")
    elif "drill_down" not in data:
        tools.append("drill_down")
    tools.append("trend" if "trend" not in data else "finish")
    return tools


def amount(value, metric):
    return f"{abs(value):,} 单" if metric == "orders" else f"¥{abs(value)/100:,.2f}"


def direction(x):
    return "增加" if x > 0 else "减少" if x < 0 else "持平"


def narrate(analysis):
    data = analysis.data
    ids = {step["tool"]: step["id"] for step in analysis.steps}
    summary = data["compare"]
    metric, delta, pct = summary["metric"], summary["delta"], summary["pct"]
    change = "与前期持平" if not delta else ("上升" if delta > 0 else "下降") + (
        f" {abs(pct):.2f}%" if pct is not None else " " + amount(delta, metric))
    title = f'{summary["label"]}{change}'
    facts = []
    if pct is None:
        facts.append({"text": "前期为零，不计算环比百分比。", "refs": [ids["compare"]]})
    if "breakdown" in data:
        part = data["breakdown"]
        main = next(r for r in part["rows"] if r["name"] == part["lead"])
        if delta:
            label = "减少" if delta < 0 else "增加"
            title += f'，{part["lead"]}{label}最多'
            offset = sum(r["delta"] for r in part["rows"] if delta * r["delta"] < 0)
            text = (f'{main["name"]}{direction(main["delta"])} {amount(main["delta"], metric)}，'
                    f'占整体净变动的 {main["delta"]/delta:.1%}。')
            if offset:
                opposite = "上升" if delta < 0 else "下降"
                text += f"同期{opposite}的{part['label']}合计抵消了 {amount(offset, metric)}。"
            facts.append({"text": text, "refs": [ids["compare"], ids["breakdown"]]})
        elif main["delta"]:
            facts.append({"text": f'各组增减相抵，{main["name"]}的绝对变动最大。',
                          "refs": [ids["breakdown"]]})
        if "drill_down" in data:
            drill = data["drill_down"]
            sub = next(r for r in drill["rows"] if r["name"] == drill["lead"])
            text = f'{main["name"]}中，{sub["name"]}{direction(sub["delta"])}'
            if sub["delta"]:
                text += " " + amount(sub["delta"], metric)
            facts.append({"text": text + "。", "refs": [ids["drill_down"]]})
    else:
        prev, curr = (data["trend"][k] for k in ("previous", "current"))
        peak = max(curr, key=lambda p: p["value"])
        less = sum(a["value"] < b["value"] for a, b in zip(curr, prev))
        facts.append({"text": f'本期峰值在 {peak["date"]}，为 {amount(peak["value"], metric)}。'
                      f'本期有 {less} 天低于前期对应日。', "refs": [ids["trend"]]})
    return {"title": title, "facts": facts}


def run(db, question, planner=None):
    if not isinstance(question, str) or not 1 <= len(question.strip()) <= 300:
        raise ValueError("请输入 1 至 300 个字符的问题")
    policy = planner or RulePlanner(question)
    analysis = Analysis(db)
    trace = []

    def output(status, **fields):
        usage = getattr(policy, "usage", [])
        if usage and None not in usage:
            fields["total_tokens"] = sum(usage)
        return dict(status=status, question=question, mode=policy.mode, trace=trace, **fields)

    for _ in range(MAX_TURNS):
        allowed = available(analysis.data)
        name = None
        try:
            name, args = policy.choose(analysis.data, allowed)
            validate(name, args, allowed)
            if name == "clarify":
                return output("clarify", reason=args["reason"], message=REASONS[args["reason"]])
            # validate checks the state-specific allowlist before dispatch.
            result = getattr(analysis, name)(**args)
            trace.append(analysis.steps[-1])
            if name == "finish":
                return output("ok", **narrate(analysis))
            policy.observe(result)
        except Rejected as exc:
            trace.append({"tool": name if isinstance(name, str) else "invalid", "error": str(exc)})
            policy.observe({"error": str(exc), "allowed": allowed})
        except (InsufficientData, Inconsistent, ProviderError) as exc:
            return output("blocked", message=str(exc))
    return output("blocked", message=f"已达到 {MAX_TURNS} 轮调用上限，未生成未经核验的报告。")


def markdown(report):
    if report["status"] != "ok":
        return report["message"]
    tools = {step["tool"]: step["result"] for step in report["trace"] if "result" in step}
    c = tools["compare"]
    lines = ["# " + report["title"], "", report["question"], "",
             f'数据截至 {c["end"]}，以 {c["days"]} 天为一周期。规划模式 {report["mode"]}。',
             f'本期 {amount(c["current"], c["metric"])}，前期 {amount(c["previous"], c["metric"])}。', ""]
    for fact in report["facts"]:
        lines.append(f'- {fact["text"]} [{", ".join(fact["refs"])}]')
    lines += ["", "分组贡献用于定位变动，不足以推断因果。", "", "## 执行证据"]
    for step in report["trace"]:
        if "sql" in step:
            lines += ["", f'### {step["id"]} · {step["title"]}', "",
                      "~~~sql", step["sql"], "~~~", "", "绑定参数 " + repr(step["params"])]
    return "\n".join(lines)
