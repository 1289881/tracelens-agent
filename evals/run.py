"""Run the same assertions against the offline policy or a configured model."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import time

from tracelens.agent import run
from tracelens.planner import ModelPlanner
from tracelens.store import connect

CASES = json.loads(Path(__file__).with_name("cases.json").read_text("utf8"))


def judge(case, report):
    if "clarify" in case:
        return {"正确澄清": report["status"] == "clarify" and report["reason"] == case["clarify"],
                "未查询订单": not any("sql" in s for s in report["trace"])}
    if report["status"] != "ok":
        return {"成功完成": False}
    steps = {s["tool"]: s["result"] for s in report["trace"] if "result" in s}
    summary = steps["compare"]
    part, sub = steps.get("breakdown", {}), steps.get("drill_down", {})
    refs = {step["id"] for step in report["trace"] if "id" in step}
    return {
        "指标与窗口": all(case[k] == summary[k] for k in ("metric", "days")),
        "两期数值": all(case[k] == summary[k] for k in ("current", "previous")),
        "维度与贡献项": case.get("dimension") == part.get("dimension") and case.get("lead") == part.get("lead"),
        "下钻结果": case.get("drill") == sub.get("lead"),
        "证据完整": bool(report["facts"]) and all(f["refs"] and set(f["refs"]) <= refs for f in report["facts"]),
        "核验通过": "trend" in steps and all(steps["finish"].values()),
    }


def evaluate(db, model=False):
    for i, case in enumerate(CASES, 1):
        q = case["question"]
        start = time.perf_counter()
        report = run(db, q, ModelPlanner(q) if model else None)
        ms = round((time.perf_counter() - start) * 1000)
        checks = judge(case, report)
        yield dict(id=i, question=q, passed=all(checks.values()), checks=checks, turns=len(report["trace"]),
                   rejected=sum("error" in step for step in report["trace"]), status=report["status"],
                   expected=case, latency_ms=ms, mode=report["mode"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with closing(connect()) as db:
        rows = list(evaluate(db, args.model))
    for r in rows:
        errors = [k for k, v in r["checks"].items() if not v]
        print("PASS" if r["passed"] else "FAIL", r["id"], r["question"], " ".join(errors))
    passed = sum(row["passed"] for row in rows)
    print(f"{passed}/{len(rows)} passed")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(rows, ensure_ascii=False, indent=2), "utf8")
    raise SystemExit(int(passed != len(rows)))
