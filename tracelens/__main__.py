"""python -m tracelens [QUESTION] [--csv ORDERS] [--model] [--json]"""
import argparse
from contextlib import closing
import csv
import json
from pathlib import Path
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit
import webbrowser

from .agent import run, markdown
from .store import connect
from .planner import ModelPlanner

DOCS = Path(__file__).resolve().parents[1] / "docs"
FILES = {"index.html": "text/html", "style.css": "text/css", "app.js": "text/javascript",
         "cases.js": "text/javascript", "mark.svg": "image/svg+xml"}


def handler(db, model, custom=False):
    count, start, end = db.execute("SELECT COUNT(*), MIN(date), MAX(date) FROM orders").fetchone()

    class Handler(BaseHTTPRequestHandler):
        def send_bytes(self, data, mime="application/json", status=200):
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def allowed(self):
            host = f"127.0.0.1:{self.server.server_port}"
            return self.headers.get("Host") == host and self.headers.get("Origin", f"http://{host}") == f"http://{host}"

        def do_GET(self):
            path = urlsplit(self.path).path[1:] or "index.html"
            if not self.allowed() or path not in FILES:
                return self.send_error(404)
            data = (DOCS / path).read_bytes()
            if path == "index.html":
                env = json.dumps(dict(model=model, custom=custom, count=count, start=start, end=end))
                data = data.replace(b"/*local-config*/", ("window.LOCAL=" + env).encode())
            self.send_bytes(data, FILES[path])

        def do_POST(self):
            if not self.allowed() or self.path != "/analyze" or self.headers.get_content_type() != "application/json":
                return self.send_error(403)
            try:
                size = int(self.headers["Content-Length"] or 0)
                if not 0 < size <= 4096:
                    raise ValueError
                question = json.loads(self.rfile.read(size))["question"]
                report = run(db, question, ModelPlanner(question) if model else None)
                self.send_bytes(json.dumps(report).encode())
            except (KeyError, TypeError, ValueError):
                self.send_bytes(b'{"error":"Invalid question"}', status=400)

    return Handler


def main():
    parser = argparse.ArgumentParser(description="TraceLens · 经营数据分析")
    parser.add_argument("question", nargs="?")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--model", action="store_true", help="使用环境变量指定的工具调用模型")
    parser.add_argument("--csv", type=Path, help="本地订单文件")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", help="启动服务后打开浏览器")
    args = parser.parse_args()
    if args.csv:
        with args.csv.open(encoding="utf-8-sig", newline="") as f:
            db = connect(f)
    else:
        db = connect()
    with closing(db):
        if args.question:
            result = run(db, args.question, ModelPlanner(args.question) if args.model else None)
            print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else markdown(result))
            return {"ok": 0, "clarify": 2, "blocked": 3}[result["status"]]
        with HTTPServer(("127.0.0.1", args.port), handler(db, args.model, bool(args.csv))) as server:
            url = f"http://127.0.0.1:{server.server_port}"
            print("TraceLens", url, "· Ctrl+C 退出", flush=True)
            if args.open:
                webbrowser.open(url)
            server.serve_forever()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, csv.Error) as exc:
        sys.exit(str(exc))
