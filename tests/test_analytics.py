from contextlib import closing
from io import StringIO
import sqlite3
import unittest

from tracelens.agent import run
from tracelens.planner import RulePlanner
from tracelens.store import connect
from tracelens.tools import Analysis, Inconsistent


def orders(first=100, second=90, channel="A", omit=0):
    lines = ["order_id,date,channel,category,paid,refund"]
    for i in range(1, 15):
        if i == omit:
            continue
        price = first if i <= 7 else second
        lines.append(f"{i},2026-09-{i:02},{channel},one,{price},0")
    return StringIO("\n".join(lines))


class AnalyticsTests(unittest.TestCase):
    def test_query_only(self):
        with closing(connect(orders())) as db:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("UPDATE orders SET paid=0")

    def test_data_hole_blocks_conclusion(self):
        with closing(connect(orders(omit=4))) as db:
            result = run(db, "销售额趋势")
            self.assertEqual(result["status"], "blocked")
            self.assertNotIn("title", result)

    def test_no_division_by_zero(self):
        with closing(connect(orders(0, 0))) as db:
            result = run(db, "净销售额按品类拆分")
            self.assertIsNone(result["trace"][0]["result"]["pct"])
            self.assertIn("持平", result["title"])
            self.assertNotIn("100%", result["title"])

    def test_new_nonzero_revenue(self):
        with closing(connect(orders(0, "0.01"))) as db:
            result = run(db, "净销售额趋势")
            self.assertIn("¥0.07", result["title"])
            self.assertIsNone(result["trace"][0]["result"]["pct"])

    def test_quoted_segment_stays_a_parameter(self):
        value = "Bob's Store"
        with closing(connect(orders(channel=value))) as db:
            report = run(db, "销售额为什么变化")
            drill = report["trace"][2]
            self.assertEqual(drill["params"][-1], value)
            self.assertNotIn(value, drill["sql"])

    def test_different_orders_change_drill_choice(self):
        for old, new, leader in [(500, 10, "offline"), (500, 490, "A")]:
            extra = [f"b{i},2026-09-{i:02},offline,two,{old if i <= 7 else new},0"
                     for i in range(1, 15)]
            raw = orders(100, 50).read() + "\n" + "\n".join(extra)
            with closing(connect(StringIO(raw))) as db:
                result = run(db, "为什么销售额变化")
                self.assertEqual(result["trace"][2]["args"], {"segment": leader})

    def test_absent_segment_filled_with_zero(self):
        raw = orders().read() + "\n15,2026-09-02,B,another,200,10"
        with closing(connect(StringIO(raw))) as db:
            result = run(db, "为什么销售额变化")
            self.assertEqual(result["trace"][1]["result"]["rows"][0]["current"], 0)
            self.assertEqual(result["trace"][2]["args"]["segment"], "B")

    def test_corrupted_trend_stops_report(self):
        with closing(connect(orders())) as db:
            tools = Analysis(db)
            tools.compare("net", 7)
            tools.trend()["current"][0]["value"] += 1
            with self.assertRaises(Inconsistent):
                tools.finish()

    def test_reject_invalid_csv(self):
        raw = orders().read()
        for invalid in [raw + "\n" + raw.splitlines()[1], raw.replace(",100,0", ",1,2"),
                        raw.replace(",100,0", ",NaN,0"), raw.replace(",100,0", ",1.111,0"),
                        raw.replace("channel", "region"), raw.replace("09-01", "13-01")]:
            with self.assertRaises(ValueError):
                connect(StringIO(invalid))

    def test_ambiguous_or_unsupported_intents_stop(self):
        for q in ("昨天净销售额", "今年GMV", "GMV 和订单量", "30 天销售额", "近7天下单用户"):
            self.assertEqual(RulePlanner(q).choose({}, [])[0], "clarify")

    def test_empty_question_rejected(self):
        with self.assertRaises(ValueError):
            run(None, " ")
