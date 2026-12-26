"""Contracts for the dashboard examples and the historical date picker."""

import asyncio

import pandas as pd
import pytest

from app.agents.graph import require_results, run
from app.agents.understanding import Clarify, followup, local_plan, normalize_period
from app.analytics import Plan, resolve
from app.verification import agree
from mcp_server.worker import calculate


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("What was our highest selling product in 2017?", Plan("bestsellers", "product", "2017", top=5)),
        ("Top 5 products on 2017-11-24", Plan("bestsellers", "product", "2017-11-24", top=5)),
        ("Most 1-star categories", Plan("one_star", "category", top=5)),
        ("Revenue by state, Q3 2017", Plan("revenue", "state", "2017-Q3")),
        ("Late delivery %, Nov 2017", Plan("late", period="2017-11")),
    ],
)
def test_workspace_questions(question, expected):
    assert local_plan(question) == expected
    assert resolve(expected.sql(), "sql") == expected
    assert resolve(expected.python(), "python") == expected


@pytest.mark.parametrize("question", ["revenue by state, q3", "late delivery %, nov"])
def test_missing_year_requires_explicit_choice(question):
    with pytest.raises(Clarify) as exc:
        normalize_period(question)
    choices = exc.value.choices
    assert choices
    assert all(local_plan(q).period for q in choices)


def test_yesterday_prompts_for_snapshot_day():
    result, _ = asyncio.run(run("What was our highest selling product yesterday?", "Match", None, None))
    assert result["status"] == "Clarification"
    assert result["calendar"] == {"min": "2016-09-04", "max": "2018-09-03"}
    assert all(local_plan(q).measure == "bestsellers" for q in result["choices"])
    with pytest.raises(Clarify):
        local_plan("Top 5 products on 2017-02-30")


def test_product_revenue_is_compared_independently():
    frames = {
        "order_items": pd.DataFrame(
            {"order_id": ["1", "2", "1"], "product_id": ["p", "p", "q"], "price": [12, 33, 8]}
        ),
        "orders": pd.DataFrame({"order_id": ["1", "2"], "date": ["2017-11-24", "2017-11-25"]}),
    }
    rows = calculate(local_plan("Top 5 products on 2017-11-24"), frames)
    assert rows == [{"label": "p", "value": 1, "revenue": 12}, {"label": "q", "value": 1, "revenue": 8}]
    assert agree(rows, rows)
    assert not agree(rows, [rows[0], {**rows[1], "revenue": 25}])


def test_only_matching_empty_sales_results_offer_a_new_date():
    with pytest.raises(Clarify) as exc:
        require_results([], [], "bestsellers")
    assert exc.value.calendar
    with pytest.raises(Clarify, match="No matching data"):
        require_results([{"value": None}], [{"value": None}], "late")
    # A one-sided empty result must continue to the disagreement check.
    require_results([], [{"value": 1}], "bestsellers")


def test_review_totals_do_not_double_count_items():
    frames = {
        "orders": pd.DataFrame({"order_id": ["1", "2"]}),
        "order_reviews": pd.DataFrame({"order_id": ["1", "2"], "review_score": ["1", "4"]}),
        "order_items": pd.DataFrame({"order_id": ["1", "1", "2"], "product_id": ["a", "b", "b"]}),
        "products": pd.DataFrame(
            {"product_id": ["a", "b"], "product_category_name": ["books", "books"]}
        ),
    }
    assert calculate(local_plan("Most 1-star categories"), frames) == [{"label": "books", "value": 1}]


def test_quarter_boundaries():
    frames = {
        "orders": pd.DataFrame(
            {
                "order_id": list("abcd"),
                "date": ["2017-06-30", "2017-07-01", "2017-09-30", "2017-10-01"],
            }
        )
    }
    plan = local_plan("Orders in Q3 2017")
    assert calculate(plan, frames) == [{"value": 2}]


def test_followups_preserve_filters():
    assert followup("Top 5 products on 2018-01-15", "2017") == "Top 5 products on 2017-01-15"
    assert followup("Revenue in 2017", "by state") == "Revenue by state in 2017"
    assert followup("Revenue by state in Q3 2017", "2018") == "Revenue by state in Q3 2018"
