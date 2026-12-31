"""Bounded analytics language. Strings submitted to MCP must match a compiler output."""

from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from functools import cache

from app.catalog import SAMPLES

# source, value column (or row count), aggregation, display name
MEASURES = {
    "orders": ("orders", "order_id", "count", "order count"),
    "item_value": ("order_items", "price", "sum", "recorded item value in BRL"),
    "units_ordered": ("order_items", "order_id", "count", "units ordered"),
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
DELIVERED_METRICS = {
    "units_ordered": "units",
    "price": "selling_price",
    "item_value": "revenue",
    "freight": "delivered_freight",
}
DELIVERED_ONLY = (*DELIVERED_METRICS.values(), "bestsellers")
ITEMS = (*DELIVERED_METRICS, *DELIVERED_METRICS.values())
PERIOD_METRICS = ("orders", "late", *ITEMS)
BASE_MEASURES = tuple(MEASURES)
MEASURES.update(
    {
        "units": ("order_items", "order_id", "count", "units sold"),
        "selling_price": ("order_items", "price", "mean", "average selling price in BRL"),
        "revenue": ("order_items", "price", "sum", "revenue in BRL"),
        "delivered_freight": ("order_items", "freight_value", "sum", "delivered shipping fees in BRL"),
        "reviews": ("order_reviews", "review_score", "count", "review count"),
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

    def __post_init__(self):
        if self.measure in DELIVERED_ONLY:
            if self.status and self.status != "delivered":
                raise ValueError("Sales metrics require delivered orders.")
            object.__setattr__(self, "status", "delivered")

    @property
    def group_title(self):
        return "city and state" if self.group == "city" else self.group

    @property
    def shows_sample_size(self):
        return bool(self.group) and MEASURES[self.measure][2] == "mean"

    @property
    def question(self):
        base = MEASURES[self.measure][3].capitalize().replace("brl", "BRL")
        if self.group:
            base += f" by {self.group_title}"
            if self.measure != "reviews":
                base += f" (top {self.top})"
        if self.period:
            base += f" in {self.period}"
        if self.status and self.measure not in DELIVERED_ONLY:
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
            if self.group == "city":
                columns[table].add("customer_state")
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

    @property
    def ranked(self):
        return bool(self.group) and self.measure != "reviews"

    def sql_group(self):
        if not self.group:
            return ""
        if self.group == "city":
            return "CONCAT(customers.customer_city, ' (', customers.customer_state, ')')"
        table, col = GROUPS[self.group]
        if col == "date":
            return f"LEFT(orders.date, {4 if self.group == 'year' else 7})"
        return f"{table}.{col}"

    def sql(self, *, include_ties=False):
        source, value, op, _ = MEASURES[self.measure]
        _, joins = self.sources()
        expr = f"{source}.{value}"
        aggregate = {
            "count": f"COUNT({expr})",
            "nunique": f"COUNT(DISTINCT {expr})",
            "sum": f"SUM({expr})",
            "mean": f"AVG(CAST({expr} AS DECIMAL(20,6)))",
        }[op]
        if self.measure == "late":
            aggregate = (
                "AVG((DATE(orders.order_delivered_customer_date) > "
                "DATE(orders.order_estimated_delivery_date)) * 100)"
            )
        metric = aggregate
        aggregate += " AS value"
        if self.measure == "bestsellers":
            aggregate += ", SUM(order_items.price) AS revenue"
        if self.shows_sample_size:
            # COUNT(column) uses the same non-null observations as AVG.
            aggregate += f", COUNT({expr}) AS sample_size"
        if include_ties and self.ranked:
            # RANGE ends at the last equal metric, before the alphabetical limit.
            aggregate += (
                f", COUNT(*) OVER (ORDER BY {metric} DESC "
                "RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS last_peer"
            )
        group = self.sql_group()
        lines = [
            f"SELECT {group + ' AS label, ' if group else ''}{aggregate}",
            f"FROM {source}",
        ]
        lines.extend(f"JOIN {b} ON {a}.{key} = {b}.{key}" for a, b, key in joins)
        filters = self.filters()
        if self.group == "city":
            filters.extend(
                ["customers.customer_city IS NOT NULL", "customers.customer_state IS NOT NULL"]
            )
        elif group:
            filters.append(f"{group} IS NOT NULL")
        if filters:
            lines.append("WHERE " + " AND ".join(filters))
        if self.measure == "reviews":
            # Include all five scores even when a filter leaves a score with no reviews.
            buckets = " UNION ALL ".join(f"SELECT '{score}' AS label" for score in range(1, 6))
            counts = "\n".join([*lines, "GROUP BY 1"])
            return (
                "SELECT s.label, COALESCE(r.value, 0) AS value\n"
                f"FROM ({buckets}) AS s\n"
                f"LEFT JOIN (\n{counts}\n) AS r ON r.label = s.label\n"
                "ORDER BY s.label"
            )
        if self.group == "city":
            lines.extend(
                [
                    "GROUP BY customers.customer_city, customers.customer_state",
                    "ORDER BY value DESC, customers.customer_city ASC, customers.customer_state ASC",
                    f"LIMIT {self.top}",
                ]
            )
        elif group:
            lines.extend(["GROUP BY 1", "ORDER BY value DESC, 1 ASC", f"LIMIT {self.top}"])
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

    def python(self, *, include_ties=False):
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
        if self.measure == "reviews":
            lines.extend(
                [
                    "scores = pd.to_numeric(df.review_score)",
                    "result = scores.value_counts().reindex(range(1, 6), fill_value=0)",
                ]
            )
            return "\n".join(lines)
        if self.measure == "rating":
            lines.append("df.review_score = pd.to_numeric(df.review_score)")
        if self.measure == "late":
            lines.extend(
                [
                    "df = df.dropna(subset=['order_delivered_customer_date', 'order_estimated_delivery_date'])",
                    "actual = pd.to_datetime(df.order_delivered_customer_date).dt.date",
                    "estimated = pd.to_datetime(df.order_estimated_delivery_date).dt.date",
                    "df['late'] = (actual > estimated) * 100",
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
            if include_ties:
                lines.extend(self.tie_lines("units"))
            return "\n".join(lines)
        return self.python_aggregate(lines, op, value, include_ties)

    def tie_lines(self, values):
        return [
            f"values = {values}",
            f"remaining = values.iloc[{self.top}:]",
            f"ties_omitted = 0 if remaining.empty else int(remaining.eq(values.iloc[{self.top - 1}]).sum())",
        ]

    def python_group(self, lines):
        if not self.group:
            return "df"
        if self.group == "city":
            return "df.groupby(['customer_city', 'customer_state'], sort=True)"
        col = GROUPS[self.group][1]
        label = "df." + col
        if col == "date":
            label += f".str[:{4 if self.group == 'year' else 7}]"
        lines.append(f"df['label'] = {label}")
        return "df.groupby('label', sort=True)"

    def python_aggregate(self, lines, op, value, include_ties):
        args = "min_count=1" if op == "sum" else ""
        target = self.python_group(lines)
        if self.shows_sample_size:
            result = f"{target}['{value}'].agg(value='mean', sample_size='count')"
        else:
            result = f"{target}['{value}'].{op}({args})"
        if self.group:
            by = "'value', " if self.shows_sample_size else ""
            result += f".sort_values({by}ascending=False, kind='stable')"
            if include_ties:
                lines.append("ranked = " + result)
                lines.extend(self.tie_lines("ranked['value']" if self.shows_sample_size else "ranked"))
                result = "ranked"
            result += f".head({self.top})"
        lines.append("result = " + result)
        if self.group == "city":
            lines.append("result.index = [f'{city} ({state})' for city, state in result.index]")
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
    if measure == "reviews":
        return ["score"]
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


def canonical_plans():
    # Delivered items have a single canonical plan so compiled expressions stay unique.
    for plan in base_plans():
        if plan.measure in DELIVERED_METRICS:
            if plan.status == "delivered":
                continue
            if not plan.status and not (plan.measure == "item_value" and plan.group == "status"):
                yield replace(plan, measure=DELIVERED_METRICS[plan.measure])
        yield plan


@cache
def plans():
    # Keep the review bank fixed while supporting date choices in the workspace.
    extra = [Plan("reviews", "score", status=s, top=5) for s in SAMPLES["order_status"]]
    for year in ("", "2016", "2017", "2018"):
        extra.extend(
            (
                Plan("reviews", "score", year, top=5),
                Plan("one_star", "category", year, top=5),
                Plan("bestsellers", "product", year, top=5),
            )
        )
    for offset in range((LAST_SALE - FIRST_SALE).days + 1):
        day = FIRST_SALE + timedelta(days=offset)
        extra.append(Plan("bestsellers", "product", day.isoformat(), top=5))
    for year in range(2016, 2019):
        for suffix in [*(f"{i:02}" for i in range(1, 13)), "Q1", "Q2", "Q3", "Q4"]:
            period = f"{year}-{suffix}"
            for metric in PERIOD_METRICS:
                extra.extend(Plan(metric, group, period) for group in ("", "state"))
            extra.append(Plan("bestsellers", "product", period, top=5))
    return (*canonical_plans(), *extra)


@cache
def compiled(path):
    if path not in ("sql", "python"):
        raise ValueError("Invalid path")
    return {getattr(p, path)(): p for p in plans()}


def resolve(code, path):
    if len(code) > 2048 or code not in compiled(path):
        raise ValueError("Only approved analytics expressions are supported")
    return compiled(path)[code]
