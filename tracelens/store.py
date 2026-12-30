"""Order-grain input. Monetary fields are stored in integer cents."""
import csv
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
import random
import sqlite3

FIELDS = ("order_id", "date", "channel", "category", "paid", "refund")
CHANNELS = ("信息流广告", "自然搜索", "达人直播", "会员社群")
CATEGORIES = ("数码配件", "美妆个护", "家居日用", "运动户外")


def sample_orders():
    """Eight weeks. Only the fixture knows which slice has the planted shock."""
    rng = random.Random(712)
    start = date(2026, 8, 3)
    for i in range(56):
        day = (start + timedelta(days=i)).isoformat()
        for j, channel in enumerate(CHANNELS):
            for k, category in enumerate(CATEGORIES):
                volume = (49, 32, 23, 17)[j] * (1.35, 1.05, .95, .72)[k]
                volume *= (1, .90, 1.08, 1, 1.15, 1.34, 1.24)[i % 7]
                volume *= 1 + .012 * (i // 7)
                if i >= 49:
                    volume *= ((.17, .62, .68, .56)[k], 1.09, .94, 1.07)[j]
                n = round(volume * rng.uniform(.88, 1.12))
                for idx in range(n):
                    paid = rng.randint(70, 132) * (218, 164, 96, 192)[k]
                    rate = .13 if i >= 49 and j == 2 and k == 1 else .038
                    refund = paid if rng.random() < rate else 0
                    yield f"{i}-{j}-{k}-{idx}", day, channel, category, paid, refund


def cents(value):
    try:
        number = Decimal(value)
        if not number.is_finite() or not 0 <= number <= 10**9 or number.as_tuple().exponent < -2:
            raise ValueError
        return int(number * 100)
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("金额需为 0 至 10 亿之间的数，最多两位小数") from None


def csv_orders(source):
    reader = csv.DictReader(source, strict=True)
    if not reader.fieldnames or sorted(reader.fieldnames) != sorted(FIELDS):
        raise ValueError("CSV 表头应为 " + ",".join(FIELDS))
    seen = set()
    for i, row in enumerate(reader, 2):
        try:
            if i > 100001:
                raise ValueError("最多 10 万行")
            if None in row or None in row.values():
                raise ValueError("列数不一致")
            key, day, channel, category, paid, refund = (row[k].strip() for k in FIELDS)
            if not key or key in seen or len(key) > 128:
                raise ValueError("订单 ID 为空、重复或过长")
            seen.add(key)
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError("日期格式应为 YYYY-MM-DD")
            if not all(v and v.isprintable() and len(v) <= 40 for v in (channel, category)):
                raise ValueError("渠道与品类必须为 1 至 40 个可打印字符")
            paid, refund = cents(paid), cents(refund)
            if refund > paid:
                raise ValueError("退款超过支付金额")
            yield key, day, channel, category, paid, refund
        except (ValueError, OverflowError) as exc:
            raise ValueError(f"CSV 第 {i} 行有误，{exc}") from None


def connect(source=None):
    db = sqlite3.connect(":memory:")
    try:
        db.execute("""CREATE TABLE orders (
            order_id TEXT PRIMARY KEY, date TEXT, channel TEXT, category TEXT,
            paid INTEGER, refund INTEGER)""")
        rows = sample_orders() if source is None else csv_orders(source)
        db.executemany("INSERT INTO orders VALUES (?,?,?,?,?,?)", rows)
        if not db.execute("SELECT 1 FROM orders LIMIT 1").fetchone():
            raise ValueError("没有可分析的订单")
        for column in ("channel", "category"):
            if db.execute(f"SELECT COUNT(DISTINCT {column}) FROM orders").fetchone()[0] > 50:
                raise ValueError(f"{column} 最多支持 50 个不同值")
        db.execute("CREATE INDEX by_date ON orders(date)")
        db.commit()
        db.execute("PRAGMA query_only = ON")
        return db
    except Exception:
        db.close()
        raise
