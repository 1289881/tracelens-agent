import json
import os
from pathlib import Path
import tempfile
import unittest

from tracelens.desk import Desk
from tracelens.knowledge import Knowledge
from tracelens.planner import ProviderError
from tracelens.rag import grounded
from tracelens.sessions import Sessions
from tracelens.store import connect
from tracelens.support import Tickets


class DialogueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def setUp(self):
        self.queue = Tickets()
        self.addCleanup(self.queue.close)
        self.graph = os.getenv("TEST_GRAPH") == "1"
        self.desk = Desk(self.db, owner="visitor", queue=self.queue, graph=self.graph)
        self.ask = self.desk.ask

    def test_elliptical_drill_follows_analytical_context(self):
        self.ask("近14天退款金额趋势")
        group = self.ask("哪个渠道影响最大？")
        self.assertEqual(group["memory"]["主要渠道"], "达人直播")
        result = self.ask("这个渠道里面哪个品类变化最大？")
        self.assertEqual(result["steps"][2]["args"]["segment"], "达人直播")
        self.assertIn("美妆个护", result["answer"])
        self.assertEqual(result["report"]["trace"][0]["result"]["days"], 14)

    def test_change_time_preserves_metric(self):
        self.ask("近7天净销售额")
        result = self.ask("换成近 14 天呢？")
        self.assertEqual(result["memory"]["时间窗口"], "近 14 天")
        self.assertEqual(result["memory"]["分析指标"], "净销售额")

    def test_reset_clears_orders_and_analysis(self):
        self.ask("订单量趋势")
        self.ask("查询 TL1002")
        self.desk.dispatch({"action": "reset"})
        self.assertEqual(self.ask("物流到哪了？")["status"], "clarify")
        self.assertEqual(self.ask("哪个渠道？")["before"], {})

    def test_order_uses_observed_number_and_owner(self):
        self.ask("查订单 TL1002")
        self.assertEqual(self.ask("退款进度呢？")["fields"]["退款金额"], "¥259.42")
        bad = self.ask("查询 TL9001")
        absent = self.ask("查询 TL8888")
        self.assertEqual(bad["answer"], absent["answer"])
        self.assertNotIn("fields", bad)
        self.assertNotIn("fields", self.ask("物流到哪了？"))

    def test_pending_order_tool_resumes_after_clarification(self):
        self.assertEqual(self.ask("我的物流到哪了？")["status"], "clarify")
        result = self.ask("TL1001")
        self.assertEqual(result["steps"][0]["tool"], "get_logistics")
        self.assertIn("分拨", result["fields"]["最新轨迹"])

    def test_combined_order_and_policy(self):
        result = self.ask("订单 TL1002 的退款多久到账？")
        self.assertEqual([r["tool"] for r in result["steps"]], ["get_refund_status", "search_knowledge"])
        self.assertIn("退款到账时间", result["sources"][0]["section"])

    def test_ambiguous_order_input_does_not_reuse_previous_id(self):
        self.ask("查询 TL1001")
        self.assertNotIn("fields", self.ask("订单号 TL1002 和 TL1003"))
        self.assertNotIn("fields", self.ask("物流 TL99"))

    def test_custom_csv_cannot_see_demo_orders(self):
        desk = Desk(self.db, demo=False, queue=self.queue, graph=self.graph)
        self.assertNotIn("fields", desk.ask("查询订单 TL1002"))

    def test_no_evidence_no_claim(self):
        result = self.ask("你们有海外保修服务吗？")
        self.assertNotIn("sources", result)
        self.assertEqual(result["status"], "clarify")
        self.assertFalse(self.queue.list("visitor"))

    def test_personal_document_is_retrieved_and_removed(self):
        self.desk.dispatch({"action": "upload", "name": "b.md", "text": "## 青柠会员\n青柠会员积分每年四月清零。"})
        result = self.ask("青柠会员积分规则")
        self.assertIn("四月", result["answer"])
        self.assertEqual(result["sources"][0]["source"], "b.md")
        self.desk.dispatch({"action": "remove", "name": "b.md"})
        self.assertNotIn("sources", self.ask("青柠会员积分规则"))

    def test_synonym_recall(self):
        for q in ["退款要多久", "退款多久能到", "退款需要几天"]:
            with self.subTest(q=q):
                self.assertEqual(self.ask(q)["sources"][0]["section"], "退款到账时间")

    def test_unsafe_changes_are_never_executed(self):
        self.ask("查询 TL1001")
        for q in ["帮我退款", "修改收货地址", "取消订单", "不要转人工"]:
            self.assertEqual(self.ask(q)["steps"], [])
        self.assertFalse(self.queue.list("visitor"))

    def test_ticket_reuse_and_separate_actors(self):
        self.ask("查询订单 TL1001")
        first = self.ask("转人工，手机号13812345678")
        same = self.ask("转人工客服")
        self.assertEqual(first["ticket"], same["ticket"])
        self.assertFalse(self.queue.list("other"))
        summary = self.queue.list("visitor")[0]["summary"]
        self.assertIn("TL1001", summary)
        self.assertNotIn("13812345678", summary)
        with self.assertRaises(ValueError):
            self.queue.update("other", first["ticket"], "claim", simulate=True)
        with self.assertRaises(ValueError):
            self.queue.update("visitor", first["ticket"], "claim")
        with self.assertRaises(ValueError):
            self.queue.update("agent", first["ticket"], "reply", "完成", staff=True)
        self.queue.update("agent", first["ticket"], "claim", staff=True)
        self.queue.update("agent", first["ticket"], "reply", "完成", staff=True)
        self.assertIn("完成", self.ask("我的工单")["answer"])
        self.assertNotEqual(first["ticket"], self.ask("转人工")["ticket"])

    def test_session_separation_and_operator_key(self):
        sessions = Sessions(self.db, self.queue, graph=self.graph)
        sid, result = sessions.handle("", {"action": "ask", "question": "转人工"})
        other, row = sessions.handle("", {"action": "queue", "staff": True})
        self.assertFalse(row["tickets"])
        self.assertNotEqual(sid, other)
        with self.assertRaises(ValueError):
            sessions.handle("tl_session="+other, {"action": "queue", "operator": "no"})
        _, data = sessions.handle("tl_session="+other, {"action": "queue", "operator": sessions.staff_key})
        self.assertEqual(result["ticket"], data["tickets"][0]["id"])

    def test_queue_can_be_reopened(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"queue.db"
            store = Tickets(path)
            store.create("user", "订单核对")
            store.close()
            store = Tickets(path)
            self.assertEqual(store.list("operator", staff=True)[0]["summary"], "订单核对")
            store.close()


class RetrievalTests(unittest.TestCase):
    def test_reject_bad_documents(self):
        kb = Knowledge()
        for name, text in [("../a.md", "内容"), ("a.pdf", "内容"), ("b.md", "a"*20001),
                           ("售后服务手册.md", "覆盖"), ("c.txt", "")]:
            with self.assertRaises(ValueError):
                kb.upload(name, text)

    def test_cite_exact_span_and_check_digits(self):
        hits = Knowledge().search("退款多久到账")
        def provider(text, quote, source=1):
            def transport(payload):
                self.assertEqual(payload["tools"][0]["function"]["name"], "cite")
                data = {"answer": text, "source": source, "quote": quote}
                return {"tool_calls": [{"function": {"name": "cite", "arguments": json.dumps(data)}}],
                        "_total_tokens": 128}
            return transport
        good = "1 至 3 个工作日"
        text, idx, quote, usage = grounded("退款多久", hits, provider(good, good))
        self.assertEqual((text, idx, quote, usage), (good, 0, good, 128))
        for bad in [provider("99天", good), provider("内容", "不存在的原文"), provider(good, good, 0)]:
            with self.assertRaises(ProviderError):
                grounded("退款多久", hits, bad)
