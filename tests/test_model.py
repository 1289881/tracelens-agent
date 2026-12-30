"""Protocol and state-machine tests with no real model or credentials."""
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import threading
import unittest
from unittest.mock import patch

from tracelens.agent import MAX_TURNS, run
from tracelens.planner import ModelPlanner, ProviderError
from tracelens.store import connect
from .test_analytics import orders


def call(name, idx=0, **args):
    return {"role": "assistant", "tool_calls": [
        {"id": f"call_{idx}", "type": "function",
         "function": {"name": name, "arguments": json.dumps(args)}}]}


class ModelTests(unittest.TestCase):
    def execute(self, transport):
        q = "净销售额为什么下降？"
        with closing(connect(orders())) as db:
            return run(db, q, ModelPlanner(q, transport))

    def test_http_tool_loop_uses_observations(self):
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                idx = len(requests)
                requests.append(payload)
                if idx == 0:
                    message = call("compare", idx, metric="net", days=7)
                elif idx == 1:
                    message = call("breakdown", idx, dimension="channel")
                elif idx == 2:
                    observation = json.loads(payload["messages"][-1]["content"])
                    message = call("drill_down", idx, segment=observation["lead"])
                else:
                    message = call("trend" if idx == 3 else "finish", idx)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"choices": [{"message": message}]}).encode())

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                config = dict(TRACE_BASE_URL=f"http://127.0.0.1:{server.server_port}/v1",
                              TRACE_MODEL="stub", TRACE_API_KEY="", NO_PROXY="127.0.0.1")
                with patch.dict(os.environ, config), closing(connect(orders())) as db:
                    q = "净销售额为什么下降"
                    res = run(db, q, ModelPlanner(q))
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["trace"][2]["args"]["segment"], "A")
        self.assertEqual(len(requests), 5)
        self.assertEqual(requests[-1]["messages"][-1]["tool_call_id"], "call_3")
        self.assertEqual([t["function"]["name"] for t in requests[0]["tools"]], ["compare", "clarify"])
        self.assertNotIn("order_id", json.dumps(requests))

    def test_repair_after_illegal_order_and_schema(self):
        messages = iter([call("finish"), call("compare", 1, metric="net", days="7"),
                         call("compare", 2, metric="net", days=7),
                         call("trend", 3), call("finish", 4)])
        result = self.execute(lambda _: next(messages))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(sum("error" in s for s in result["trace"]), 2)

    def test_exhaustion_does_not_invent_answer(self):
        for bad in [call("raw_sql", sql="SELECT 1"), call("compare", days=True, metric="net"),
                    call("compare", days=7, metric="net", extra="unexpected"),
                    {"content": "Net revenue grew by 9000%!"}, {"tool_calls": []}]:
            result = self.execute(lambda _: bad)
            self.assertEqual(result["status"], "blocked")
            self.assertEqual(len(result["trace"]), MAX_TURNS)
            self.assertNotIn("title", result)
            self.assertFalse(any("sql" in t for t in result["trace"]))

    def test_model_must_use_observed_lead(self):
        responses = iter([call("compare", metric="net", days=7),
                          call("breakdown", dimension="channel")])
        result = self.execute(lambda _: next(responses, call("drill_down", segment="imagined")))
        self.assertEqual(result["status"], "blocked")
        self.assertIn("lead", result["trace"][-1]["error"])

    def test_provider_error_no_silent_fallback(self):
        def fail(_):
            raise ProviderError("test outage")
        result = self.execute(fail)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["mode"], "model")
        self.assertEqual(result["message"], "test outage")
