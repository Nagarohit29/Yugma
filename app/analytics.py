"""Bounded analytics language. Strings submitted to MCP must match a compiler output."""

from dataclasses import asdict, dataclass
from functools import cache

from app.catalog import SAMPLES

# source, value column (or row count), aggregation, display name
MEASURES = {
    "orders": ("orders", "order_id", "count", "order count"),
    "revenue": ("order_items", "price", "sum", "revenue in BRL"),
    "units": ("order_items", "order_id", "count", "units sold"),
    "freight": ("order_items", "freight_value", "sum", "shipping fees in BRL"),
    "price": ("order_items", "price", "mean", "average item price in BRL"),
    "payments": ("order_payments", "payment_value", "sum", "payments in BRL"),
    "rating": ("order_reviews", "review_score", "mean", "average review score"),
    "customers": ("customers", "customer_unique_id", "nunique", "unique customers"),
    "late": ("orders", "order_delivered_customer_date", "mean", "late delivery percentage"),
}
GROUPS = {
    "state": ("customers", "customer_state"),
    "city": ("customers", "customer_city"),
    "status": ("orders", "order_status"),
    "year": ("orders", "date"),
    "month": ("orders", "date"),
    "product": ("order_items", "product_id"),
    "category": ("products", "product_category_name"),
    "seller": ("order_items", "seller_id"),
    "payment type": ("order_payments", "payment_type"),
    "score": ("order_reviews", "review_score"),
    "seller state": ("sellers", "seller_state"),
}
EDGES = [
    ("order_items", "products", "product_id"),
    ("order_items", "sellers", "seller_id"),
    ("orders", "customers", "customer_id"),
    ("order_items", "orders", "order_id"),
    ("order_payments", "orders", "order_id"),
    ("order_reviews", "orders", "order_id"),
]
ITEMS = ("units", "revenue", "price", "freight")


@dataclass(frozen=True)
class Plan:
    measure: str
    group: str = ""
    period: str = ""
    status: str = ""
    top: int = 10

    @property
    def question(self):
        base = MEASURES[self.measure][3].capitalize().replace("brl", "BRL")
        if self.group:
            base += f" by {self.group} (top {self.top})"
        if self.period:
            base += f" in {self.period}"
        if self.status:
            base += f" for {self.status} orders"
        return base

    def sources(self):
        source, value, _, _ = MEASURES[self.measure]
        columns = {source: {value}}
        if self.measure == "late":
            columns[source].add("order_estimated_delivery_date")
        if self.group:
            table, col = GROUPS[self.group]
            columns.setdefault(table, set()).add(col)
        if self.period:
            columns.setdefault("orders", set()).add("date")
        if self.status:
            columns.setdefault("orders", set()).add("order_status")
        if "customers" in columns and len(columns) > 1:
            columns.setdefault("orders", set())
        return columns, self.join_path(source, columns)

    @staticmethod
    def join_path(source, columns):
        joins = []
        seen = {source}
        while seen != set(columns):
            for a, b, key in EDGES:
                if a in columns and b in columns and (a in seen) != (b in seen):
                    left, right = (a, b) if a in seen else (b, a)
                    columns[left].add(key)
                    columns[right].add(key)
                    joins.append((left, right, key))
                    seen.add(right)
                    break
            else:
                raise ValueError("Unsupported join")
        return joins

    def sql(self):
        source, value, op, _ = MEASURES[self.measure]
        _, joins = self.sources()
        expr = f"{source}.{value}"
        aggregate = {
            "count": f"COUNT({expr})",
            "nunique": f"COUNT(DISTINCT {expr})",
            "sum": f"SUM({expr})",
            "mean": f"AVG({expr}::numeric)",
        }[op]
        if self.measure == "late":
            aggregate = "AVG((orders.order_delivered_customer_date > orders.order_estimated_delivery_date)::int * 100)"
        group = ""
        if self.group:
            table, col = GROUPS[self.group]
            group = f"{table}.{col}"
            if col == "date":
                group = f"LEFT(orders.date, {4 if self.group == 'year' else 7})"
        lines = [
            f"SELECT {group + ' AS label, ' if group else ''}{aggregate} AS value",
            f"FROM {source}",
        ]
        lines.extend(f"JOIN {b} ON {a}.{key} = {b}.{key}" for a, b, key in joins)
        filters = []
        if self.measure == "late":
            filters.extend(
                [
                    "orders.order_delivered_customer_date IS NOT NULL",
                    "orders.order_estimated_delivery_date IS NOT NULL",
                ]
            )
        if self.period:
            filters.append(f"orders.date LIKE '{self.period}%'")
        if self.status:
            filters.append(f"orders.order_status = '{self.status}'")
        if group:
            filters.append(f"{group} IS NOT NULL")
        if filters:
            lines.append("WHERE " + " AND ".join(filters))
        if group:
            lines.extend(["GROUP BY 1", "ORDER BY value DESC NULLS LAST, 1 ASC", f"LIMIT {self.top}"])
        return "\n".join(lines)

    def python(self):
        source, value, op, _ = MEASURES[self.measure]
        _, joins = self.sources()
        lines = [f"df = {source}.copy()"]
        for _, other, key in joins:
            lines.append(f"df = df.merge({other}, on='{key}', how='inner')")
        if self.period:
            lines.append(f"df = df[df.date.str.startswith('{self.period}', na=False)]")
        if self.status:
            lines.append(f"df = df[df.order_status == '{self.status}']")
        if self.measure == "rating":
            lines.append("df.review_score = pd.to_numeric(df.review_score)")
        if self.measure == "late":
            lines.extend(
                [
                    "df = df.dropna(subset=['order_delivered_customer_date', 'order_estimated_delivery_date'])",
                    "df['late'] = (df.order_delivered_customer_date > df.order_estimated_delivery_date) * 100",
                ]
            )
            value = "late"
        args = "min_count=1" if op == "sum" else ""
        target = "df"
        if self.group:
            col = GROUPS[self.group][1]
            label = "df." + col
            if col == "date":
                label += f".str[:{4 if self.group == 'year' else 7}]"
            lines.append(f"df['label'] = {label}")
            target = "df.groupby('label', sort=True)"
        result = f"{target}['{value}'].{op}({args})"
        if self.group:
            result += f".sort_values(ascending=False, kind='stable').head({self.top})"
        lines.append("result = " + result)
        return "\n".join(lines)

    def example(self, tier=1, provenance="generated"):
        return {
            "question": self.question,
            "plan": asdict(self),
            "sql": self.sql(),
            "pandas": self.python(),
            "tier": tier,
            "polarity": "positive",
            "provenance": provenance,
        }


def dimensions(measure):
    keys = ["", "state", "city", "year", "month", "status"]
    if measure in ITEMS:
        keys += ["product", "category", "seller", "seller state"]
    if measure == "payments":
        keys.append("payment type")
    if measure == "rating":
        keys.append("score")
    return keys


@cache
def plans():
    out = []
    for metric in MEASURES:
        for group in dimensions(metric):
            for n in [1, 5, 10] if group else [10]:
                out.extend(Plan(metric, group, year, top=n) for year in ["", "2016", "2017", "2018"])
                out.extend(
                    Plan(metric, group, status=status, top=n) for status in SAMPLES["order_status"]
                )
    return tuple(out)


@cache
def compiled(path):
    if path not in ("sql", "python"):
        raise ValueError("Invalid path")
    return {getattr(p, path)(): p for p in plans()}


def resolve(code, path):
    if len(code) > 2048 or code not in compiled(path):
        raise ValueError("Only approved analytics expressions are supported")
    return compiled(path)[code]
