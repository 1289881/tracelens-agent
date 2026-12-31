"""Freeze four initial views, actual offline evals and the browser's Python source."""
from contextlib import closing
import json
from pathlib import Path
import sys

from tracelens.agent import run
from tracelens.desk import Desk
from tracelens.store import connect
from .run import CASES, evaluate
from .dialogues import evaluate_dialogues

ROOT = Path(__file__).resolve().parents[1]


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def save(name, text):
    path = ROOT / "docs" / name
    if "--check" in sys.argv:
        if text != path.read_text(encoding="utf8"):
            raise SystemExit(f"{name} changed. Run python -m evals.build")
    else:
        with path.open("w", encoding="utf8", newline="\n") as out:
            out.write(text)


def build():
    with closing(connect()) as db:
        reports = [run(db, c["question"]) for c in CASES[:4]]
        results = list(evaluate(db))
        for row in results:
            del row["latency_ms"]
        if not all(row["passed"] for row in results):
            raise SystemExit("Failing cases. Run python -m evals.run")
        count, start, end = db.execute("SELECT COUNT(*), MIN(date), MAX(date) FROM orders").fetchone()
        replays = []
        for questions in [
            ["近 7 天净销售额趋势", "哪个渠道影响最大？", "这个渠道里哪个品类影响最大？"],
            ["查询订单 TL1002", "退款进度呢？", "退款多久到账？", "转人工处理"],
            ["查询订单 TL1001", "物流到哪了？", "物流不更新怎么办？"],
        ]:
            desk = Desk(db)
            turns = []
            for question in questions:
                turn = desk.ask(question)
                del turn["elapsed"]
                turns.append(turn)
            desk.queue.close()
            replays.append(turns)
        dialogues = list(evaluate_dialogues(db))
        if not all(row["passed"] for row in dialogues):
            raise SystemExit("Failing dialogues. Run python -m evals.dialogues")
        demo = dict(count=count, start=start, end=end, reports=reports, results=results,
                    replays=replays, dialogues=dialogues)
        save("cases.js", "window.DEMO=" + compact(demo) + "\n")
    sources = {p.name: p.read_text("utf8") for p in sorted((ROOT / "tracelens").glob("*.py"))
               if p.name not in {"__main__.py", "workflow.py", "sessions.py"}}
    save("engine.json", compact(sources) + "\n")


if __name__ == "__main__":
    build()
