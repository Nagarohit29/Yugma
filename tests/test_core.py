import asyncio
import json
from collections import Counter
from uuid import uuid4

import pandas as pd
import pytest

from app.agents.bank import HOLDOUT, candidates
from app.agents.graph import run
from app.agents.retrieval import index
from app.agents.understanding import local_plan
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


def test_bank():
    assert 150 <= len(candidates()) <= 250
    assert set(Counter(e["tier"] for e in candidates())) == {1, 2, 3, 4}
    for ex in candidates():
        assert ex["provenance"] == "generated"
        assert local_plan(ex["question"]) == Plan(**ex["plan"])
        assert Plan(**ex["plan"]) not in HOLDOUT


def test_corruption():
    assert "purchased_at" in corrupt_sql("orders")
    assert "DD/MM/YYYY" in corrupt_sql("orders")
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
            {"order_id": ["a", "b"], "customer_id": ["d", "e"], "date": ["2018", "2017"]}
        ),
        "customers": pd.DataFrame({"customer_id": ["d", "e"], "customer_state": ["SP", "RJ"]}),
    }
    assert calculate(Plan("revenue", "state", "2018"), frames) == [{"label": "SP", "value": 1}]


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
