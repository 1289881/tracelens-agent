"""Account-scoped order tools and a separate writable SQLite ticket queue."""
import re
import sqlite3


# Public aliases map to real rows of the deterministic fixture. No customer PII.
DEMO_ORDERS = [
    ("TL1001", "demo", "55-0-0-0", "运输中", "星河快递", "已到达分拨中心", "无退款"),
    ("TL1002", "demo", "54-0-0-12", "已退款", "星河快递", "退件已签收", "退款已审核，银行处理中"),
    ("TL1003", "demo", "52-0-0-0", "已签收", "云杉速运", "已签收", "无退款"),
    ("TL9001", "other", "52-0-0-3", "已退款", "云杉速运", "退件已签收", "原路退回"),
]


class Orders:
    def __init__(self, db, demo=True):
        self.demo = demo
        self.db = db

    def lookup(self, account, number, tool):
        if not self.demo:
            return None
        # The account is assigned by the application, never supplied by the model.
        values = ",".join(["(?,?,?,?,?,?,?)"] * len(DEMO_ORDERS))
        query = f"""WITH delivery(alias,owner,oid,stage,carrier,tracking,refund_stage)
                    AS (VALUES {values})
                    SELECT date, category, paid, refund, stage, carrier, tracking, refund_stage
                    FROM delivery JOIN orders ON oid=order_id WHERE owner=? AND alias=?"""
        row = self.db.execute(query, [v for record in DEMO_ORDERS for v in record] +
                              [account, number]).fetchone()
        if not row:
            return None
        day, item, paid, refund, stage, carrier, tracking, progress = row
        fields = {
            "get_order_detail": {"订单日期": day, "品类": item, "支付金额": f"¥{paid/100:.2f}", "状态": stage},
            "get_logistics": {"承运商": carrier, "最新轨迹": tracking, "物流单号": "••••" + number[-4:]},
            "get_refund_status": {"退款金额": f"¥{refund/100:.2f}", "退款进度": progress},
        }
        return {"订单号": number, **fields[tool]}


def redact(text):
    text = re.sub(r"[\w.+-]+@[\w.-]+\.\w+", "[邮箱]", text)
    return re.sub(r"(?<!\d)\d(?:[ -]?\d){6,18}(?!\d)", "[号码]", text)[:500]


class Tickets:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS tickets (
            id INTEGER PRIMARY KEY, owner TEXT NOT NULL, summary TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT '待接单', reply TEXT NOT NULL DEFAULT '',
            created TEXT DEFAULT CURRENT_TIMESTAMP, updated TEXT DEFAULT CURRENT_TIMESTAMP)""")
        self.db.commit()

    def close(self):
        self.db.close()

    def list(self, owner, staff=False):
        query = "SELECT id,summary,status,reply,created,updated FROM tickets"
        params = ()
        if not staff:
            query += " WHERE owner=?"
            params = (owner,)
        return [dict(row) for row in self.db.execute(query + " ORDER BY id DESC LIMIT 100", params)]

    def create(self, owner, summary):
        with self.db:
            existing = self.db.execute(
                "SELECT id FROM tickets WHERE owner=? AND status!='已回复' ORDER BY id DESC LIMIT 1",
                (owner,)).fetchone()
            if existing:
                return existing[0], False
            cur = self.db.execute("INSERT INTO tickets(owner,summary) VALUES (?,?)", (owner, redact(summary)))
            return cur.lastrowid, True

    def update(self, owner, number, action, reply="", *, staff=False, simulate=False):
        if not staff and not simulate:
            raise ValueError("请先输入本机客服口令。")
        if type(number) is not int or not 0 < number < 2**31:
            raise ValueError("无效工单号。")
        if action == "claim":
            before, after, reply = "待接单", "处理中", ""
        elif action == "reply" and isinstance(reply, str) and 1 <= len(reply.strip()) <= 500:
            before, after, reply = "处理中", "已回复", redact(reply.strip())
        else:
            raise ValueError("请填写 1 至 500 字的回复。")
        with self.db:
            cur = self.db.execute("""UPDATE tickets SET status=?,reply=?,updated=CURRENT_TIMESTAMP
                WHERE id=? AND status=? AND (owner=? OR ?=1)""",
                (after, reply, number, before, owner, int(staff)))
            if not cur.rowcount:
                raise ValueError("工单不存在或状态已更新，请刷新。")
