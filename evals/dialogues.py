"""Short multi-turn tasks. Expectations are kept separate from runtime routing."""
from contextlib import closing
from tracelens.desk import Desk
from tracelens.store import connect


SCENARIOS = [
    ("沿用指标和时间", ["近 14 天退款金额趋势", "哪个渠道影响最大？"],
     "analysis", "达人直播", "breakdown"),
    ("从主要渠道继续下钻", ["近 7 天净销售额趋势", "主要是哪个渠道导致的？", "这个渠道哪个品类影响最大？"],
     "analysis", "数码配件", "drill_down"),
    ("改变周期", ["近 7 天净销售额趋势", "改成 14 天呢？"], "analysis", "10.05%", "compare"),
    ("补齐订单编号", ["查一下物流", "TL1001"], "order", "分拨中心", "get_logistics"),
    ("沿用订单编号", ["查询订单 TL1002", "退款进度呢？"], "order", "银行处理中", "get_refund_status"),
    ("切换订单", ["查询订单 TL1002", "改查 TL1003", "物流呢"], "order", "已签收", "get_logistics"),
    ("从订单转到知识库", ["查询订单 TL1002", "退款多久到账？"],
     "knowledge", "1 至 3 个工作日", "search_knowledge"),
    ("检索不到时澄清", ["退货条件是什么？", "你们有海外保修服务吗？"],
     "knowledge", "没有足够依据", "search_knowledge"),
    ("无权访问的订单", ["查询订单 TL1001", "查询 TL9001"],
     "order", "未找到当前账号可查看的订单", "get_order_detail"),
    ("重复转人工", ["查询订单 TL1001", "转人工处理", "转人工处理"],
     "handoff", "无需重复提交", "create_ticket"),
]


def evaluate_dialogues(db, model=False):
    for name, questions, route, target, tool in SCENARIOS:
        desk = Desk(db, model=model)
        with closing(desk.queue):
            turns = [desk.ask(q) for q in questions]
            last = turns[-1]
            text = last["answer"] + " ".join(last.get("fields", {}).values())
            checks = {"末轮意图": last["route"] == route,
                      "末轮工具": any(s["tool"] == tool for s in last["steps"]),
                      "关键结果": target in text,
                      "执行状态": all(t.get("status") != "blocked" for t in turns)}
            if route == "handoff":
                checks["工单去重"] = len(desk.queue.list(desk.owner)) == 1
            if route == "knowledge" and "没有足够依据" not in target:
                checks["原文引用"] = any(target in p["text"] for p in last.get("sources", []))
            yield dict(name=name, questions=questions, expected=target, tool=tool, checks=checks,
                       passed=all(checks.values()))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", action="store_true")
    args = parser.parse_args()
    with closing(connect()) as db:
        results = list(evaluate_dialogues(db, args.model))
    for result in results:
        print("PASS" if result["passed"] else "FAIL", result["name"], result["checks"])
    raise SystemExit(int(not all(r["passed"] for r in results)))
