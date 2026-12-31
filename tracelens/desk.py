"""Conversation state and tools shared by the local server and the browser worker."""
import re
import time
from dataclasses import dataclass, field

from .agent import run
from .knowledge import Knowledge, GUIDES
from .planner import ModelPlanner, ProviderError
from .rag import grounded
from .support import Orders, Tickets, redact
from .tools import METRICS, DIMS

ORDER = re.compile(r"(?<![a-zA-Z0-9])TL[\s-]?(\d{4,12})(?!\d)", re.I)
HANDOFF = re.compile(r"转(?:接)?(?:给)?人工|人工客服|找客服|联系人工|人工处理|创建工单|申请人工")
WRITE = re.compile(r"取消订单|帮我退|提交退款|申请退款|给我退款|改(?:一下)?地址|修改收货地址|批准退款")
POLICY = re.compile(r"多久|几天|口径|定义|怎么算|是什么|什么是|政策|规则|手册|时效|运费|条件|如何计算|"
                    r"不更新|没更新|停滞|超过100|到账时间|怎么计算|发货时间|什么时候|知识库")
METRIC = re.compile(r"销售额|支付金额|退款金额|订单量|订单数|成交额|净收入|营收|GMV|refund amount|sales|revenue", re.I)
DIM = re.compile(r"渠道|品类|类别|类目|下钻|贡献最大|拖累|哪个|哪类")
ROUTES = ("analysis", "order", "knowledge", "handoff", "tickets", "clarify")


@dataclass
class Memory:
    metric: str = ""
    days: int = 0
    dimension: str = ""
    lead: str = ""
    order: str = ""
    pending: str = ""
    topic: str = ""
    history: list = field(default_factory=list)

    def snapshot(self):
        data = {}
        if self.metric:
            data.update({"分析指标": METRICS[self.metric][0], "时间窗口": f"近 {self.days} 天"})
        if self.lead:
            data["主要" + DIMS[self.dimension]] = self.lead
        if self.order:
            data["当前订单"] = self.order
        return data


def decide(q, m):
    """Route high-risk actions locally. Never let a model infer a customer identifier."""
    if re.search(r"不要转|不用转|先别转|不需要人工|不要创建|别创建|如何转人工|怎么转人工", q):
        return "clarify"
    if HANDOFF.search(q):
        return "handoff"
    if "工单" in q or "人工回复" in q:
        return "tickets"
    if WRITE.search(q) and not re.search(r"如何|怎么|可以|能否|能不能|流程", q):
        return "clarify"
    if ORDER.search(q) or re.search(r"订单号|查订单|我的订单|订单详情|订单状态|订单信息", q):
        return "order"
    if POLICY.search(q) and not re.search(r"按.*拆|分析.*(?:并|结合)|结合.*(?:分析|拆)|(?:订单|退款)状态是什么", q):
        return "knowledge"
    if METRIC.search(q):
        return "analysis"
    if re.search(r"物流|快递|退款进度|退款状态|退到哪|到哪了|发货了|签收了|这笔|这单|这个订单|查.*订单", q):
        return "order"
    if m.order and re.search(r"退款|退了|多少钱|支付了|订单呢", q):
        return "order"
    if m.metric and (DIM.search(q) or re.search(r"\d+\s*天|趋势|那.*呢|为什么|环比", q)):
        return "analysis"
    if DIM.search(q) and not m.metric and not re.search("比例|贡献率|怎么算", q):
        return "clarify"
    return "knowledge"


def rewrite(q, m):
    """Resolve elliptical follow-ups into explicit metric/window/first dimension."""
    if not m.metric or METRIC.search(q) and not re.search(r"换成|那|呢|改为|也看|同样", q):
        return q
    new_metric = METRIC.search(q)
    metric = new_metric[0] if new_metric else METRICS[m.metric][0]
    window = re.search(r"(\d+)\s*天", q)
    if re.search(r"上周|昨天|本月|上月|去年|年|季度|个月", q):
        return q + " " + metric
    days = window[1] if window else m.days
    suffix = "趋势"
    if m.lead and re.search(r"这个渠道|该渠道|这个品类|该品类|里面|其中|下钻|继续拆", q):
        suffix = "按" + DIMS[m.dimension] + "下钻"
    elif "品类" in q or "类目" in q or "类别" in q:
        suffix = "按品类对比"
    elif "渠道" in q:
        suffix = "按渠道对比"
    elif "为什么" in q or "原因" in q:
        suffix = "分析原因"
    elif m.dimension and "趋势" not in q:
        suffix = "按" + DIMS[m.dimension] + "对比"
    return f"近{days}天{metric}{suffix}"


class Desk:
    def __init__(self, db, *, owner="browser", queue=None, model=False, demo=True, graph=False):
        self.db, self.owner, self.model = db, owner, model
        self.queue = queue if queue is not None else Tickets()
        self.orders = Orders(db, demo)
        self.memory = Memory()
        self.kb = Knowledge()
        self.graph = None
        if graph:
            from .workflow import compile_flow
            self.graph = compile_flow(self)

    def reset(self):
        self.memory = Memory()

    def dispatch(self, body, *, staff=False, simulate=False):
        action = body.get("action")
        if action == "ask":
            return self.ask(body.get("question"))
        if action == "reset":
            self.reset()
            return {"ok": True}
        if action == "upload":
            self.kb.upload(body.get("name"), body.get("text"))
            action = "sources"
        if action == "remove":
            name = body.get("name")
            if not isinstance(name, str) or name not in self.kb.uploads:
                raise ValueError("只可删除本次导入的文档。")
            del self.kb.uploads[name]
            self.kb.index()
            action = "sources"
        if action == "sources":
            return {"guides": list(GUIDES), "files": list(self.kb.uploads), "passages": len(self.kb.docs)}
        if action in ("reply", "claim"):
            self.queue.update(self.owner, body.get("id"), action, body.get("reply"),
                              staff=staff, simulate=simulate)
            action = "queue"
        if action == "queue":
            return {"tickets": self.queue.list(self.owner, staff), "staff": staff, "simulate": simulate}
        raise ValueError("未知操作。")

    def ask(self, question):
        if not isinstance(question, str) or not 1 <= len(question.strip()) <= 300:
            raise ValueError("请输入 1 至 300 字的问题。")
        q = question.strip()
        started = time.perf_counter()
        state = {"q": q, "before": self.memory.snapshot()}
        if self.graph:
            state = self.graph.invoke(state)
        else:
            route = decide(q, self.memory)
            state.update(route=route, result=self.execute(route, q))
        result = state["result"]
        result.update(question=q, route=state["route"], before=state["before"],
                      memory=self.memory.snapshot(), elapsed=round((time.perf_counter()-started)*1000),
                      runtime="LangGraph" if self.graph else "Python")
        self.memory.history.append((q, result["answer"], [s["tool"] for s in result["steps"]]))
        self.memory.history = self.memory.history[-6:]
        self.memory.topic = state["route"]
        return result

    def execute(self, route, q):
        handlers = {"analysis": self.analysis, "order": self.order, "knowledge": self.knowledge,
                    "handoff": self.handoff, "tickets": self.tickets, "clarify": self.clarify}
        return handlers[route](q)

    def analysis(self, q):
        m = self.memory
        resolved = rewrite(q, m)
        if ("这个渠道" in q or "这个品类" in q) and not m.lead:
            return answer("请先拆分渠道或品类，我才能确定你指的是哪一组。", [],
                          ["哪个渠道影响最大？", "按品类对比"])
        report = run(self.db, resolved, ModelPlanner(resolved) if self.model else None)
        steps = report["trace"]
        if report["status"] != "ok":
            return answer(report["message"], steps, ["近 7 天净销售额趋势", "转人工处理"],
                          resolved=resolved, status=report["status"])
        data = {s["tool"]: s["result"] for s in steps if "result" in s}
        c, group = data["compare"], data.get("breakdown", {})
        m.metric, m.days = c["metric"], c["days"]
        m.pending = ""
        m.dimension, m.lead = group.get("dimension", ""), group.get("lead", "")
        text = report["title"] + "。\n" + "\n".join(f["text"] for f in report["facts"])
        prompts = ["哪个渠道影响最大？", "按品类对比", "换成近 14 天呢？"]
        if m.lead:
            sub = "品类" if m.dimension == "channel" else "渠道"
            if "drill_down" in data:
                child = data["drill_down"]["lead"]
                text = f"{m.lead}中，净变动方向上贡献最大的{sub}是{child}。\n" + text
                prompts = ["贡献率怎么算？", "换成近 14 天呢？", "转人工复核"]
            else:
                prompts = [f"这个{DIMS[m.dimension]}里哪个{sub}影响最大？", "换成近 14 天呢？"]
        extras = {}
        if re.search("结合|手册|知识库|政策", q):
            key = "退款到账时间" if c["metric"] == "refund" else "销售额异常排查"
            hits = self.kb.search(key)
            steps.append(step("search_knowledge", {"query": key}, hits))
            if hits:
                extras["sources"] = hits
                text += "\n手册参考：" + hits[0]["text"]
        return answer(text, steps, prompts, resolved=resolved, report=report, **extras)

    def order(self, q):
        m = self.memory
        matches = ORDER.findall(q)
        if not self.orders.demo:
            return answer("当前为自定义 CSV。文件没有账号归属和履约信息，已关闭订单明细查询。", [], ["转人工处理"])
        if len(matches) > 1 or ("TL" in q.upper() and not matches) or (not matches and re.search(r"\d{4,}", q)):
            m.order = ""
            return answer("请一次提供一个完整的 TL 订单号。", [], ["查询订单 TL1001"])
        tool = ("get_logistics" if re.search(r"物流|快递|到哪了|发货了|签收了", q) else
                "get_refund_status" if re.search(r"退款|退到哪|退了", q) else
                m.pending if m.pending and matches else "get_order_detail")
        num = "TL"+matches[0] if matches else m.order
        if not num:
            m.pending = tool
            return answer("请提供订单号。演示账号可以查看 TL1001、TL1002 和 TL1003。", [],
                          ["TL1001", "TL1002", "TL1003"], status="clarify")
        m.pending = ""
        fields = self.orders.lookup("demo", num, tool)
        calls = [step(tool, {"order_id": num}, fields or {"found": False})]
        if not fields:
            m.order = ""
            return answer("未找到当前账号可查看的订单。请核对订单号。", calls, ["查询订单 TL1001", "转人工处理"],
                          status="clarify")
        m.order = num
        text = {"get_order_detail": "已查到订单详情。", "get_logistics": "已查到最新物流记录。",
                "get_refund_status": "已查到这笔订单的退款进度。"}[tool]
        follow = ["物流到哪了？", "退款进度呢？", "转人工处理"]
        if tool == "get_refund_status":
            follow = ["退款多久到账？", "查看订单详情", "转人工处理"]
        if tool == "get_logistics":
            follow = ["物流不更新怎么办？", "查看订单详情", "转人工处理"]
        if "到账" in q and POLICY.search(q):
            guide = self.knowledge("退款到账时间")
            return answer(text + "\n" + guide["answer"], calls + guide["steps"], follow,
                          fields=fields, sources=guide.get("sources", []))
        return answer(text, calls, follow, fields=fields)

    def knowledge(self, q):
        if self.memory.order and re.search(r"多久.*到账|几天到账", q) and "退款" not in q:
            q = "退款" + q
        hits = self.kb.search(q)
        steps = [step("search_knowledge", {"query": q}, hits)]
        if not hits:
            return answer("知识库中没有足够依据。可以换个问法、导入相关文档，或申请人工核查。", steps,
                          ["转人工处理", "退款多久到账？"], status="clarify")
        text, tokens = hits[0]["text"], None
        if self.model:
            try:
                text, index, quote, tokens = grounded(q, hits)
                hits = [hits[index], *hits[:index], *hits[index+1:]]
                steps.append(step("cite", {"section": hits[0]["section"]}, {"quote": quote}))
            except ProviderError as exc:
                return answer(str(exc), steps, ["转人工处理"], sources=hits, status="blocked")
        return answer(text, steps, ["退货运费谁承担？", "转人工处理"], sources=hits, total_tokens=tokens)

    def clarify(self, q):
        if WRITE.search(q):
            return answer("我没有修改订单或执行退款的权限。需要人工核实，确认后可创建工单。", [],
                          ["转人工处理", "退款到账时间"], status="clarify")
        return answer("请说明指标和时间范围，或输入订单号。我不会自动创建工单。", [],
                      ["近 7 天净销售额趋势", "查询订单 TL1001"], status="clarify")

    def handoff(self, q):
        m = self.memory
        context = " · ".join(m.snapshot().values())
        history = [f"{question[:80]} → {response[:72]} ({', '.join(names)})"
                   for question, response, names in m.history[-2:]]
        summary = redact("\n".join([q[:100], context, *history]))
        number, created = self.queue.create(self.owner, summary)
        text = f"工单 #{number:04d} 已进入待接单队列。" if created else f"已有未完成工单 #{number:04d}，无需重复提交。"
        return answer(text+" 可在工单面板查看人工回复。", [step("create_ticket", {"summary": summary},
                      {"id": number, "created": created})], ["查看工单进度"], ticket=number)

    def tickets(self, q):
        items = self.queue.list(self.owner)
        text = "还没有工单。"
        if items:
            row = items[0]
            text = f"工单 #{row['id']:04d} · {row['status']}" + ("\n客服回复：" + row["reply"] if row["reply"] else "")
        return answer(text, [step("list_tickets", {}, items[:1])], ["查看工单进度"] if items else ["转人工处理"])


def answer(text, steps, follow, **extra):
    return {"answer": text, "steps": steps, "follow": follow, **extra}


def step(tool, args, result):
    return {"tool": tool, "args": args, "result": result}
