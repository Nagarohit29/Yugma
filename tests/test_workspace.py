"""Contracts for the dashboard examples and the historical date picker."""

import asyncio

import pandas as pd
import pytest

from app.agents.graph import require_results, run
from app.agents.understanding import Clarify, followup, local_plan, normalize_period, split_query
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
        ("Gross revenue", Plan("revenue", status="delivered")),
        ("Recorded item value by state in Q3 2017", Plan("item_value", "state", "2017-Q3")),
        ("Revenue by status", Plan("item_value", "status")),
        (
            "Revenue in BRL by state (top 10) for canceled orders",
            Plan("item_value", "state", status="canceled"),
        ),
        ("Revenue for shipped orders", Plan("item_value", status="shipped")),
        ("Recorded item value for delivered orders", Plan("revenue")),
        ("Recorded shipping charges", Plan("freight")),
        ("Shipping fees for canceled orders", Plan("freight", status="canceled")),
        ("Shipping charges on delivered orders", Plan("delivered_freight")),
        (
            "Shipping fees in BRL by state (top 1) for delivered orders",
            Plan("delivered_freight", "state", top=1),
        ),
        ("Late delivery %, Nov 2017", Plan("late", period="2017-11")),
        ("Units sold", Plan("units", status="delivered")),
        ("Average item price", Plan("price")),
        ("Average selling price", Plan("selling_price", status="delivered")),
        ("Average item price in BRL for delivered orders", Plan("selling_price")),
        ("Average selling price by state in Q3 2017", Plan("selling_price", "state", "2017-Q3")),
        ("Average selling price by category (top 5)", Plan("selling_price", "category", top=5)),
        ("Average item price for shipped orders", Plan("price", status="shipped")),
        ("Review counts by star rating", Plan("reviews", "score", top=5)),
        ("Reviews by score for canceled orders", Plan("reviews", "score", status="canceled", top=5)),
        ("Units ordered", Plan("units_ordered")),
        ("Units ordered for canceled orders", Plan("units_ordered", status="canceled")),
        (
            "Units ordered by category for canceled orders",
            Plan("units_ordered", "category", status="canceled"),
        ),
        ("Units sold by state in 2018", Plan("units", "state", "2018")),
        ("Items ordered in Q3 2017", Plan("units_ordered", period="2017-Q3")),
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
        "orders": pd.DataFrame(
            {
                "order_id": ["1", "2"],
                "date": ["2017-11-24", "2017-11-24"],
                "order_status": ["delivered", "canceled"],
            }
        ),
    }
    rows = calculate(local_plan("Top 5 products on 2017-11-24"), frames)
    assert rows == [{"label": "p", "value": 1, "revenue": 12}, {"label": "q", "value": 1, "revenue": 8}]
    assert agree(rows, rows)
    assert not agree(rows, [rows[0], {**rows[1], "revenue": 25}])


def test_city_and_state_is_one_dimension_in_a_compound_question():
    text = "Orders by city and state and units sold by city and state"
    parts, mode = split_query(text)
    assert mode == "list"
    assert [local_plan(q) for q in parts] == [Plan("orders", "city"), Plan("units", "city")]
    assert split_query("Orders by city and revenue by state")[0] == [
        "Orders by city",
        "revenue by state",
    ]


def test_city_names_stay_separate_and_ties_sort_by_city_then_state():
    customers = pd.DataFrame(
        {
            "customer_city": ["santo andre", "santo andre", "santo andre", "belem", None, "belem"],
            "customer_state": ["SP", "PB", "SP", "PA", "SP", None],
            "customer_unique_id": ["a", "b", "a", "c", "d", "e"],
        }
    )
    plan = local_plan("Unique customers by city and state")
    assert calculate(plan, {"customers": customers}) == [
        {"label": "belem (PA)", "value": 1},
        {"label": "santo andre (PB)", "value": 1},
        {"label": "santo andre (SP)", "value": 1},
    ]


def test_review_score_distribution_keeps_empty_scores_and_counts_each_review():
    frames = {
        "order_reviews": pd.DataFrame(
            {
                "order_id": list("aabbc"),
                "review_score": ["1", "5", "4", "4", None],
            }
        ),
        "orders": pd.DataFrame(
            {
                "order_id": list("abc"),
                "order_status": ["canceled", "delivered", "canceled"],
            }
        ),
    }
    for question, expected in [
        ("Review count by score", [1, 0, 0, 2, 1]),
        ("Review count by score for canceled orders", [1, 0, 0, 0, 1]),
    ]:
        plan = local_plan(question)
        assert "AVG(" not in plan.sql()
        assert "order_items" not in plan.sql()
        assert calculate(plan, frames) == [
            {"label": str(score), "value": n} for score, n in enumerate(expected, 1)
        ]


def test_item_and_selling_prices_count_priced_lines_once():
    frames = {
        "order_items": pd.DataFrame(
            {
                "order_id": ["a", "a", "b", "c", "d", "e"],
                "price": [10, 20, 60, 100, 200, None],
                "freight_value": [5, 5, 5, 5, 5, 5],
            }
        ),
        "orders": pd.DataFrame(
            {
                "order_id": list("abcde"),
                "order_status": ["delivered", "delivered", "shipped", "canceled", "delivered"],
            }
        ),
    }
    item = local_plan("Average item price")
    selling = local_plan("Average selling price")
    assert not item.status
    assert "JOIN" not in item.sql()
    assert "orders.order_status = 'delivered'" in selling.sql()
    assert "df.order_status == 'delivered'" in selling.python()
    assert calculate(item, frames) == [{"value": 78.0}]
    assert calculate(selling, frames) == [{"value": 30.0}]
    assert calculate(local_plan("Average item price for shipped orders"), frames) == [{"value": 100}]
    with pytest.raises(Clarify, match="average item price"):
        local_plan("Average selling price for canceled orders")


def test_revenue_and_shipping_have_independent_status_and_null_filters():
    frames = {
        "order_items": pd.DataFrame(
            {
                "order_id": list("aaabc"),
                "price": [12, 8, None, 30, 40],
                "freight_value": [2, None, 3, 7, 11],
            }
        ),
        "orders": pd.DataFrame(
            {
                "order_id": list("abc"),
                "order_status": ["delivered", "shipped", "canceled"],
            }
        ),
    }
    for question, total in [
        ("Revenue", 20),
        ("Recorded item value", 90),
        ("Revenue for canceled orders", 40),
        ("Shipping fees", 23),
        ("Delivered shipping fees", 5),
        ("Shipping fees for shipped orders", 7),
    ]:
        assert calculate(local_plan(question), frames) == [{"value": total}]
    with pytest.raises(Clarify, match="shipping fees"):
        local_plan("Delivered shipping fees for canceled orders")
    with pytest.raises(ValueError):
        Plan("revenue", status="shipped")


def test_sold_and_ordered_units():
    frames = {
        "order_items": pd.DataFrame({"order_id": ["a", "a", "b", "c"]}),
        "orders": pd.DataFrame(
            {"order_id": ["a", "b", "c"], "order_status": ["delivered", "shipped", "canceled"]}
        ),
    }
    sold = local_plan("Units sold")
    ordered = local_plan("Units ordered")
    assert sold.status == "delivered"
    assert "orders.order_status = 'delivered'" in sold.sql()
    assert "JOIN" not in ordered.sql()
    assert calculate(sold, frames) == [{"value": 2}]
    assert calculate(ordered, frames) == [{"value": 4}]
    assert calculate(local_plan("Units ordered for shipped orders"), frames) == [{"value": 1}]
    with pytest.raises(Clarify, match="units ordered"):
        local_plan("Units sold for canceled orders")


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
