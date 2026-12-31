import asyncio
import hashlib
import json
from collections import Counter
from uuid import uuid4

import pandas as pd
import pytest

from app.agents.bank import HOLDOUT, candidates, difficulty
from app.agents.graph import run
from app.agents.retrieval import index, reusable_example
from app.agents.understanding import local_plan, split_query
from app.analytics import Plan, compiled, plans, resolve
from app.catalog import TABLES, dictionary
from app.verification import agree
from data.scripts.corrupt_data import corrupt_sql
from mcp_server import server
from mcp_server.worker import calculate


@pytest.mark.parametrize(
    ("a", "b", "ok"),
    [
        ("9,50", 9.5, True),
        (2, 2.005, True),
        (1, 1.006, False),
        ("nan", "nan", False),
        (None, None, False),
        (False, 0, False),
        ("1,000.00", 1000, False),
    ],
)
def test_comparison(a, b, ok):
    assert agree([{"value": a}], [{"value": b}]) is ok


def test_order_and_completeness():
    rows = [{"label": "SP", "value": 1}, {"label": "MG", "value": 1}]
    assert not agree(rows, rows[::-1])
    assert not agree(rows, rows[:1])
    assert not agree([], [])


def test_compilers():
    for path in ("sql", "python"):
        assert len(compiled(path)) == len(plans())
        for plan in plans():
            code = getattr(plan, path)()
            assert resolve(code, path) == plan


def test_approved_example_snapshot():
    # Recalculate only after human review of changed examples. The ordered JSON
    # includes the question, plan, SQL and Pandas but excludes private notes.
    encoded = json.dumps(candidates(), sort_keys=True, separators=(",", ":")).encode()
    approved = "5c2d33c593ae5fc88ff6dd74f21f10c9297e62ebdaffaad7a8a5e669fd984eff"
    assert hashlib.sha256(encoded).hexdigest() == approved, "Recheck the approved example bank"


def test_bank():
    assert 150 <= len(candidates()) <= 250
    assert set(Counter(e["tier"] for e in candidates())) == {1, 2, 3, 4}
    assert len({e["question"] for e in candidates()}) == len(candidates())
    for ex in candidates():
        assert ex["provenance"] == "generated"
        assert local_plan(ex["question"]) == Plan(**ex["plan"])
        assert Plan(**ex["plan"]) not in HOLDOUT
        assert difficulty(Plan(**ex["plan"])) == ex["tier"]
        assert reusable_example(ex)


def test_money_pairs_preserve_recorded_and_delivered_examples():
    bank = candidates()
    for recorded, delivered in [(46, 144), (81, 128), (117, 154)]:
        first, second = (bank[number - 1]["plan"] for number in (recorded, delivered))
        assert first["measure"] == "item_value"
        assert not first["status"]
        assert second == {**first, "measure": "revenue", "status": "delivered"}
        assert not reusable_example({**bank[recorded - 1], "plan": {**first, "measure": "revenue"}})
    assert bank[0]["plan"] == Plan("freight").example()["plan"]
    assert bank[122]["plan"]["measure"] == "delivered_freight"


def test_reviewed_grouping_rules():
    bank = candidates()
    assert bank[99] == Plan("late", "status", "2017", top=5).example(tier=3)
    assert [i for i, e in enumerate(bank, 1) if e["plan"]["group"] == "score"] == [44, 141]
    assert bank[78]["question"] == "Order count by month (top 5) in 2018"
    for plan in (
        Plan("rating", "score"),
        Plan("orders", "year", "2018"),
        Plan("late", "status", status="delivered"),
    ):
        assert not reusable_example(plan.example(provenance="auto-agreed"))


def test_city_examples_keep_ids_and_use_both_location_fields():
    cities = {i: e for i, e in enumerate(candidates(), 1) if e["plan"]["group"] == "city"}
    assert list(cities) == [49, 78, 90, 98, 120, 125, 135, 136, 169]
    for e in cities.values():
        plan = Plan(**e["plan"])
        assert "by city and state" in e["question"]
        assert split_query(e["question"]) == ([e["question"]], "list")
        assert local_plan(e["question"].replace("city and state", "city")) == plan
        assert "GROUP BY customers.customer_city, customers.customer_state" in e["sql"]
        assert {"customer_city", "customer_state"} <= plan.sources()[0]["customers"]
        assert not reusable_example({**e, "sql": "SELECT customer_city FROM customers"})


def test_city_join_hints_are_specific_to_execution_on_large_joins():
    plan = Plan("revenue", "city")
    sql = server.snapshot_sql(plan)
    for table in ("customers", "orders", "order_items"):
        assert f"NO_JOIN_INDEX({table})" in sql
    for other in (Plan("orders", "city"), Plan("revenue", "state")):
        assert server.snapshot_sql(other) == other.sql(include_ties=True)
    with pytest.raises(ValueError):
        resolve(sql, "sql")


def test_cutoff_ties_preserve_limit_and_alphabetical_order():
    frames = {
        "orders": pd.DataFrame(
            {
                "order_id": range(8),
                "order_status": ["z", "a", "a", "f", "e", "b", "c", "d"],
            }
        )
    }
    plan = Plan("orders", "status", top=5)
    rows = calculate(plan, frames)
    assert [r["label"] for r in rows] == list("abcde")
    assert rows[-1] == {"label": "e", "value": 1, "ties_omitted": 2}
    assert all("ties_omitted" not in row for row in rows[:-1])
    assert not agree(rows, [*rows[:-1], dict(rows[-1], ties_omitted=1)], tolerance=5)
    assert not agree(rows, [*rows[:-1], {"label": "e", "value": 1}])
    assert "RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW" in server.snapshot_sql(plan)
    assert "last_peer" not in server.snapshot_sql(Plan("reviews", "score", top=5))
    assert "last_peer" not in server.snapshot_sql(Plan("orders"))
    assert all("ties_omitted" not in row for row in calculate(Plan("orders", "status"), frames))


def test_tied_rating_leader_keeps_its_own_sample_size():
    frames = {
        "order_reviews": pd.DataFrame(
            {"review_score": ["5", "5", "5", "4"], "order_id": ["a", "b", "c", "d"]}
        ),
        "orders": pd.DataFrame({"order_id": ["a", "b", "c", "d"], "order_status": ["z", "a", "a", "b"]}),
    }
    assert calculate(Plan("rating", "status", top=1), frames) == [
        {"label": "a", "value": 5, "sample_size": 2, "ties_omitted": 1}
    ]


def test_corruption():
    assert "purchased_at" in corrupt_sql("orders")
    assert "%d/%m/%Y" in corrupt_sql("orders")
    assert "THEN NULL" in corrupt_sql("order_items")
    assert "UNION ALL" in corrupt_sql("order_items")
    assert "UNION ALL" not in corrupt_sql("customers")
    with pytest.raises(ValueError):
        corrupt_sql("unused")


def test_retrieval():
    engine = index(json.dumps(dictionary()))
    result = engine.search("revenue by state in 2018")
    assert {"orders.customer_id", "customers.customer_state", "order_items.price"} <= result[
        "columns"
    ].keys()
    assert result["joins"]
    assert result["avoid"]
    assert all(ex["polarity"] == "positive" for ex in result["examples"])
    assert engine.search("orders delivered")["sparse_weight"] > engine.search("orders")["sparse_weight"]
    assert len(result["examples"]) <= 4


def test_retrieval_skips_old_sales_examples():
    old = Plan("units_ordered").example(provenance="auto-agreed")
    old["question"] = "Units sold"
    old["plan"]["measure"] = "units"
    engine = index(json.dumps(dictionary()))
    result = engine.search("Units sold", [old])
    assert old not in result["examples"]
    assert any(e["question"] == "Units sold" for e in result["examples"])


def test_read_tools(monkeypatch):
    from contextlib import contextmanager
    from unittest.mock import MagicMock

    db = MagicMock()
    db.execute.return_value.fetchall.side_effect = [
        [(c, "text") for c in cols.split()] for cols in TABLES.values()
    ]

    @contextmanager
    def connection(uid):
        yield db

    monkeypatch.setattr(server, "connection", connection)
    assert set(server.list_tables()) == TABLES.keys()
    server.get_schema.cache_clear()
    assert server.get_schema()["joins"]
    server.get_schema.cache_clear()
    db.cursor.return_value.__enter__.return_value.fetchall.return_value = [{"value": 3}]
    assert server.run_sql_query(Plan("units").sql(), uuid4())["rows"] == [{"value": 3}]
    db.execute.return_value.fetchall.side_effect = None
    db.execute.return_value.fetchall.return_value = [("id",)]
    monkeypatch.setattr(server.subprocess, "run", lambda *a, **kw: MagicMock(stdout=b'[{"value":1}]'))
    assert server.run_python_query(Plan("units").python(), uuid4())["rows"] == [{"value": 1}]
    with pytest.raises(ValueError):
        server.capped([1, 2], 1)


def test_pandas_real_join():
    frames = {
        "order_items": pd.DataFrame({"order_id": ["a", "b"], "price": [1, 3]}),
        "orders": pd.DataFrame(
            {
                "order_id": ["a", "b"],
                "customer_id": ["d", "e"],
                "date": ["2018", "2017"],
                "order_status": ["delivered", "delivered"],
            }
        ),
        "customers": pd.DataFrame({"customer_id": ["d", "e"], "customer_state": ["SP", "RJ"]}),
    }
    assert calculate(Plan("revenue", "state", "2018"), frames) == [{"label": "SP", "value": 1}]


def test_late_delivery_uses_calendar_days():
    orders = pd.DataFrame(
        [
            ("2018-01-09 19:00:00", "2018-01-10 00:00:00", "delivered"),
            ("2018-01-10 23:59:59", "2018-01-10 00:00:00", "delivered"),
            ("2018-02-01 00:00:00", "2018-01-31 23:59:59", "delivered"),
            ("2018-01-10 00:00:00", "2018-01-10 00:00:00", "shipped"),
            (None, "2018-01-10 00:00:00", "delivered"),
            ("2018-01-11 00:00:00", None, "delivered"),
        ],
        columns=["order_delivered_customer_date", "order_estimated_delivery_date", "order_status"],
    )
    frames = {"orders": orders}
    assert calculate(Plan("late"), frames) == [{"value": 25.0}]
    assert calculate(Plan("late", "status"), frames) == [
        {"label": "delivered", "value": pytest.approx(100 / 3), "sample_size": 3},
        {"label": "shipped", "value": 0.0, "sample_size": 1},
    ]
    assert calculate(Plan("late", status="canceled"), frames) == [{"value": None}]


def test_sample_sizes_must_match_exactly():
    row = {"label": "SP", "value": 5.0, "sample_size": 9}
    assert agree([row], [row])
    for invalid in [10, 9.5, True, "9", None]:
        assert not agree([row], [{**row, "sample_size": invalid}], tolerance=10)
    assert not agree([row], [{"label": "SP", "value": 5.0}])


def test_grouped_means_keep_small_samples_and_skip_missing_prices():
    frames = {
        "order_items": pd.DataFrame(
            {"product_id": ["a", "a"] + ["b"] * 10, "price": [20, None] + [10] * 10}
        )
    }
    plan = Plan("price", "product", top=5)
    assert calculate(plan, frames) == [
        {"label": "a", "value": 20, "sample_size": 1},
        {"label": "b", "value": 10, "sample_size": 10},
    ]
    assert "COUNT(order_items.price) AS sample_size" in plan.sql()
    assert "HAVING" not in plan.sql()
    assert not reusable_example({**plan.example(), "sql": "SELECT AVG(price) FROM order_items"})


class Fixture:
    def __init__(self, bad=False):
        self.counts = Counter()
        self.bad = bad

    async def __call__(self, name, **kw):
        self.counts[name] += 1
        if name == "get_schema":
            return dictionary()
        v = 7 if self.bad and name == "run_python_query" else 1
        return {"rows": [{"value": v}]}


def test_exhaustion(monkeypatch):
    monkeypatch.setenv("MAX_REPAIRS", "2")
    call = Fixture(True)
    result, sample = asyncio.run(run("Orders", "Match", None, call))
    assert result["status"] == "Unresolved"
    assert sample is None
    assert result["attempts"] == 3
    assert call.counts["run_sql_query"] == 3
    part = result["parts"][0]
    assert part["sql"] != part["python"]


def test_parts_and_context():
    result, _ = asyncio.run(run("Revenue in 2018 vs 2017", "Match", None, Fixture()))
    assert len(result["parts"]) == 2
    assert result["difference"]["sql"] == [{"value": 0}]
    follow, _ = asyncio.run(run("What about 2017?", "Hindi", "Revenue in 2018", Fixture()))
    assert follow["resolved"] == "Revenue in 2017"
    assert follow["language"] == "Hindi"
    result, _ = asyncio.run(run("top product yesterday", "Match", None, Fixture()))
    assert result["status"] == "Clarification"


def test_relevance_stage_and_independence():
    class Stub:
        model = "test"

        def __init__(self):
            self.metrics = []

        async def ask(self, stage, prompt, data):
            if stage == "understand":
                return {"english": "Orders", "language": "Telugu"}
            if stage == "relevance":
                self.metrics.append(stage)
                return {"keep": [0]}
            if stage == "explanation":
                return {"caption": "Orders"}
            for ex in data["context"]["examples"]:
                assert ("pandas" if stage == "sql" else "sql") not in ex
            return {"measure": "orders"}

    result, _ = asyncio.run(run("Orders", "Match", None, Fixture(), frontier=Stub()))
    assert result["usage"] == ["relevance"]
    assert result["status"] == "Verified"
