"""Bounded analytics language. Strings submitted to MCP must match a compiler output."""

from dataclasses import asdict, dataclass
from datetime import date, timedelta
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
BASE_MEASURES = tuple(MEASURES)
MEASURES.update(
    {
        "bestsellers": ("order_items", "order_id", "count", "best-selling products"),
        "one_star": ("order_reviews", "order_id", "nunique", "orders with a one-star review"),
    }
)
FIRST_SALE = date(2016, 9, 4)
LAST_SALE = date(2018, 9, 3)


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
        if self.measure == "bestsellers":
            columns[source].add("price")
        if self.measure == "one_star":
            columns[source].add("review_score")
            columns["orders"] = set()
            columns["order_items"] = set()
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

    @property
    def prefixes(self):
        if "-Q" not in self.period:
            return (self.period,)
        year, quarter = self.period.split("-Q")
        end = 3 * int(quarter)
        return tuple(f"{year}-{m:02}" for m in range(end - 2, end + 1))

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
        if self.measure == "bestsellers":
            aggregate += " AS value, SUM(order_items.price) AS revenue"
        else:
            aggregate += " AS value"
        if self.measure == "late":
            aggregate = "AVG((orders.order_delivered_customer_date > orders.order_estimated_delivery_date)::int * 100) AS value"
        group = ""
        if self.group:
            table, col = GROUPS[self.group]
            group = f"{table}.{col}"
            if col == "date":
                group = f"LEFT(orders.date, {4 if self.group == 'year' else 7})"
        lines = [
            f"SELECT {group + ' AS label, ' if group else ''}{aggregate}",
            f"FROM {source}",
        ]
        lines.extend(f"JOIN {b} ON {a}.{key} = {b}.{key}" for a, b, key in joins)
        filters = self.filters()
        if group:
            filters.append(f"{group} IS NOT NULL")
        if filters:
            lines.append("WHERE " + " AND ".join(filters))
        if group:
            lines.extend(["GROUP BY 1", "ORDER BY value DESC NULLS LAST, 1 ASC", f"LIMIT {self.top}"])
        return "\n".join(lines)

    def filters(self):
        filters = []
        if self.measure == "one_star":
            filters.append("order_reviews.review_score = '1'")
        if self.measure == "late":
            filters.extend(
                [
                    "orders.order_delivered_customer_date IS NOT NULL",
                    "orders.order_estimated_delivery_date IS NOT NULL",
                ]
            )
        if self.period:
            dates = [f"orders.date LIKE '{p}%'" for p in self.prefixes]
            filters.append(dates[0] if len(dates) == 1 else "(" + " OR ".join(dates) + ")")
        if self.status:
            filters.append(f"orders.order_status = '{self.status}'")
        return filters

    def python(self):
        source, value, op, _ = MEASURES[self.measure]
        _, joins = self.sources()
        lines = [f"df = {source}.copy()"]
        for _, other, key in joins:
            lines.append(f"df = df.merge({other}, on='{key}', how='inner')")
        if self.period:
            period = self.prefixes if len(self.prefixes) > 1 else self.period
            lines.append(f"df = df[df.date.str.startswith({period!r}, na=False)]")
        if self.measure == "one_star":
            lines.append("df = df[df.review_score == '1']")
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
        if self.measure == "bestsellers":
            lines.extend(
                [
                    "products = df.groupby('product_id', sort=True)",
                    "units = products.order_id.count().sort_values(ascending=False, kind='stable')",
                    f"result = units.head({self.top}).to_frame('value')",
                    "result['revenue'] = products.price.sum(min_count=1)",
                ]
            )
            return "\n".join(lines)
        return self.python_aggregate(lines, op, value)

    def python_aggregate(self, lines, op, value):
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
    if measure == "one_star":
        return ["category"]
    if measure == "bestsellers":
        return ["product"]
    keys = ["", "state", "city", "year", "month", "status"]
    if measure in ITEMS:
        keys += ["product", "category", "seller", "seller state"]
    if measure == "payments":
        keys.append("payment type")
    if measure == "rating":
        keys.append("score")
    return keys


@cache
def base_plans():
    out = []
    for metric in BASE_MEASURES:
        for group in dimensions(metric):
            for n in [1, 5, 10] if group else [10]:
                out.extend(Plan(metric, group, year, top=n) for year in ["", "2016", "2017", "2018"])
                out.extend(
                    Plan(metric, group, status=status, top=n) for status in SAMPLES["order_status"]
                )
    return tuple(out)


@cache
def plans():
    # Keep the review bank fixed while supporting date choices in the workspace.
    extra = []
    for year in ("", "2016", "2017", "2018"):
        extra.append(Plan("one_star", "category", year, top=5))
        extra.append(Plan("bestsellers", "product", year, top=5))
    for offset in range((LAST_SALE - FIRST_SALE).days + 1):
        day = FIRST_SALE + timedelta(days=offset)
        extra.append(Plan("bestsellers", "product", day.isoformat(), top=5))
    for year in range(2016, 2019):
        for suffix in [*(f"{i:02}" for i in range(1, 13)), "Q1", "Q2", "Q3", "Q4"]:
            period = f"{year}-{suffix}"
            for metric in ("orders", "revenue", "late", "units"):
                extra.extend(Plan(metric, group, period) for group in ("", "state"))
            extra.append(Plan("bestsellers", "product", period, top=5))
    return base_plans() + tuple(extra)


@cache
def compiled(path):
    if path not in ("sql", "python"):
        raise ValueError("Invalid path")
    return {getattr(p, path)(): p for p in plans()}


def resolve(code, path):
    if len(code) > 2048 or code not in compiled(path):
        raise ValueError("Only approved analytics expressions are supported")
    return compiled(path)[code]
