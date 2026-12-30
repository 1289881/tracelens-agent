"""A bounded query language. No model-provided expression is interpolated in SQL."""
from datetime import date, timedelta

METRICS = {
    "net": ("净销售额", "SUM(paid - refund)"),
    "gross": ("支付金额", "SUM(paid)"),
    "orders": ("订单量", "COUNT(*)"),
    "refund": ("退款金额", "SUM(refund)"),
}
DIMS = {"channel": "渠道", "category": "品类"}
WINDOWS = (7, 14, 28)
LABELS = {"compare": "比较两个周期", "breakdown": "定位主要贡献项",
          "drill_down": "下钻交叉维度", "trend": "提取每日趋势", "finish": "核验分析结果"}


class Rejected(ValueError):
    """Recoverable tool-call error."""


class InsufficientData(ValueError):
    """A missing day is not silently imputed as zero sales."""


class Inconsistent(ValueError):
    """Evidence did not reconcile. Never publish a partial answer."""


def diff(previous, current):
    return {"previous": previous, "current": current, "delta": current - previous,
            "pct": round((current - previous) * 100 / previous, 2) if previous else None}


def lead(rows, delta):
    # Rank aligned impacts first, even when an opposing segment is large.
    return max(rows, key=lambda x: x["delta"] if delta > 0 else
               -x["delta"] if delta < 0 else abs(x["delta"]))


class Analysis:
    def __init__(self, db):
        self.db = db
        self.end = date.fromisoformat(db.execute("SELECT MAX(date) FROM orders").fetchone()[0])
        self.steps = []
        self.data = {}

    def record(self, name, args, result, sql, params):
        evidence = {"id": f"E{len(self.steps)+1}", "tool": name, "title": LABELS[name],
                    "args": args, "result": result, "sql": sql, "params": params}
        self.steps.append(evidence)
        self.data[name] = result
        return result

    def compare(self, metric, days):
        if metric not in METRICS or type(days) is not int or days not in WINDOWS:
            raise Rejected("未知指标或时间窗口")
        self.metric, self.days = metric, days
        self.expr = METRICS[metric][1]
        self.start = self.end - timedelta(days=days * 2 - 1)
        self.cut = self.start + timedelta(days=days)
        self.bounds = [self.cut.isoformat(), self.start.isoformat(), self.end.isoformat()]
        sql = f"""SELECT date >= ? AS current_period, {self.expr} AS value,
       COUNT(DISTINCT date) AS observed_days
FROM orders WHERE date BETWEEN ? AND ?
GROUP BY current_period ORDER BY current_period"""
        rows = self.db.execute(sql, self.bounds).fetchall()
        if len(rows) != 2 or any(r[2] != days for r in rows):
            raise InsufficientData(f"需要连续 {2*days} 天的订单。请检查日期缺口或缩短分析窗口。")
        result = dict(diff(rows[0][1], rows[1][1]), metric=metric, label=METRICS[metric][0],
                      days=days, start=self.bounds[1], cut=self.bounds[0], end=self.bounds[2])
        return self.record("compare", {"metric": metric, "days": days}, result, sql, self.bounds)

    def _group(self, dimension, parent=None, segment=None):
        if dimension not in DIMS or (parent and parent not in DIMS):
            raise Rejected("仅支持 channel 或 category")
        params = list(self.bounds)
        sql = f"""SELECT date >= ? AS current_period, {dimension}, {self.expr} AS value
FROM orders WHERE date BETWEEN ? AND ?"""
        if parent:
            sql += f" AND {parent} = ?"
            params.append(segment)
        sql += f"\nGROUP BY current_period, {dimension} ORDER BY {dimension}"
        grouped = {}
        for period, key, value in self.db.execute(sql, params):
            grouped.setdefault(key, [0, 0])[period] = value
        rows = [dict(diff(*values), name=key) for key, values in grouped.items()]
        rows.sort(key=lambda r: -abs(r["delta"]))
        total = sum(row["delta"] for row in rows)
        return {"dimension": dimension, "label": DIMS[dimension], "rows": rows,
                "lead": lead(rows, total)["name"]}, sql, params

    def breakdown(self, dimension):
        return self.record("breakdown", {"dimension": dimension}, *self._group(dimension))

    def drill_down(self, segment):
        parent = self.data["breakdown"]
        if segment != parent["lead"]:
            raise Rejected("segment 必须等于 breakdown 结果中的 lead")
        subdim = "category" if parent["dimension"] == "channel" else "channel"
        return self.record("drill_down", {"segment": segment},
                           *self._group(subdim, parent["dimension"], segment))

    def trend(self):
        sql = f"""SELECT date, {self.expr} AS value FROM orders
WHERE date BETWEEN ? AND ? GROUP BY date ORDER BY date"""
        params = self.bounds[1:]
        rows = self.db.execute(sql, params).fetchall()
        points = [{"date": d, "value": v} for d, v in rows]
        return self.record("trend", {}, {"previous": points[:self.days],
                           "current": points[self.days:]}, sql, params)

    def finish(self):
        """Independent row-wise totals check the SQL aggregates and every drill-down."""
        sql = """SELECT date, paid, refund FROM orders
WHERE date BETWEEN ? AND ? ORDER BY date"""
        params = self.bounds[1:]
        by_day = {}
        for day, paid, refund in self.db.execute(sql, params):
            value = {"net": paid - refund, "gross": paid, "orders": 1, "refund": refund}[self.metric]
            by_day[day] = by_day.get(day, 0) + value
        values = list(by_day.values())
        summary = self.data["compare"]
        tr = self.data["trend"]
        checks = {"双周期日期完整": len(values) == 2 * self.days,
                  "每日数值逐笔复算": tr["previous"] + tr["current"] ==
                  [{"date": day, "value": val} for day, val in by_day.items()],
                  "汇总与明细一致": all(
                      sum(p["value"] for p in tr[key]) == summary[key]
                      for key in ("previous", "current"))}
        target = summary
        for key in ("breakdown", "drill_down"):
            if key not in self.data:
                continue
            part = self.data[key]
            checks[part["label"] + "分组对账"] = all(
                sum(row[col] for row in part["rows"]) == target[col]
                for col in ("current", "previous", "delta"))
            target = next(row for row in part["rows"] if row["name"] == part["lead"])
        checks["差额一致"] = summary["current"] - summary["previous"] == summary["delta"]
        if not all(checks.values()):
            raise Inconsistent("核验未通过，已停止生成结论")
        return self.record("finish", {}, checks, sql, params)
