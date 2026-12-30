"""Freeze four initial views, actual offline evals and the browser's Python source."""
from contextlib import closing
import json
from pathlib import Path
import sys

from tracelens.agent import run
from tracelens.store import connect
from .run import CASES, evaluate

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
        demo = dict(count=count, start=start, end=end, reports=reports, results=results)
        save("cases.js", "window.DEMO=" + compact(demo) + "\n")
    sources = {p.name: p.read_text("utf8") for p in sorted((ROOT / "tracelens").glob("*.py"))
               if p.name != "__main__.py"}
    save("engine.json", compact(sources) + "\n")


if __name__ == "__main__":
    build()
