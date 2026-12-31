"""Frozen holdout. Compare tool output against separate analyst-written reference queries."""

import asyncio
import json
import os
import statistics
import time
from uuid import uuid4

from app.agents.bank import HOLDOUT, difficulty
from app.agents.client import tools
from app.agents.graph import run
from app.agents.understanding import local_plan
from app.database import connect
from app.verification import agree

# These questions must never be drawn from the growing bank.
QUESTIONS = {
    "How many orders?": "SELECT count(*) FROM orders",
    "Total revenue": """SELECT sum(price) FROM order_items
        WHERE order_id IN (SELECT order_id FROM orders WHERE order_status='delivered')""",
    "Top 5 categories": """SELECT product_category_name,count(*) FROM products JOIN order_items USING(product_id)
                        WHERE product_category_name IS NOT NULL
                        AND order_id IN (SELECT order_id FROM orders WHERE order_status='delivered')
                        GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 5""",
    "Revenue by state in 2018": """SELECT customer_state,sum(price) FROM customers JOIN orders USING(customer_id)
        JOIN order_items USING(order_id) WHERE purchase_year='2018' AND order_status='delivered'
        GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 10""",
    "Orders by year": "SELECT purchase_year,count(*) FROM orders GROUP BY 1 ORDER BY 2 DESC,1",
    "Average rating by state in 2017": """SELECT customer_state,avg(CAST(review_score AS DECIMAL(10,5))),count(review_score) FROM customers JOIN orders USING(customer_id)
        JOIN order_reviews USING(order_id) WHERE purchase_year='2017' GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 10""",
    "Payments by payment type": """SELECT payment_type,sum(payment_value) FROM order_payments GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 10""",
    "Late delivery percentage by state in 2018": """SELECT customer_state,
       100.0 * sum(DATEDIFF(order_delivered_customer_date, order_estimated_delivery_date) > 0) / count(*),count(*)
       FROM customers JOIN orders USING(customer_id)
       WHERE purchase_year='2018' AND order_delivered_customer_date IS NOT NULL AND order_estimated_delivery_date IS NOT NULL
       GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 10""",
}
REPEATS = 3


def reference(variant):
    if variant not in ("clean", "corrupt"):
        raise ValueError("Unknown snapshot")
    date = (
        "left(order_purchase_timestamp,4)"
        if variant == "clean"
        else """CASE WHEN substring(purchased_at,3,1)='/'
             THEN substring(purchased_at,7,4) ELSE left(purchased_at,4) END"""
    )
    expected = {}
    with connect("yugma_readonly", "ANALYTICS_PASSWORD", "yugma_" + variant) as db:
        db.execute("START TRANSACTION READ ONLY")
        for question, statement in QUESTIONS.items():
            rows = db.execute(statement.replace("purchase_year", date)).fetchall()
            expected[question] = []
            for row in rows:
                item = (
                    {"value": float(row[0])}
                    if len(row) == 1
                    else {"label": row[0], "value": float(row[1])}
                )
                if len(row) == 3:
                    item["sample_size"] = row[2]
                expected[question].append(item)
    return expected


def context_scores(columns, plan, variant):
    needed = {f"{name}.{col}" for name, cols in plan.sources()[0].items() for col in cols}
    if "orders.date" in needed:
        needed.remove("orders.date")
        needed.add("orders.purchased_at" if variant == "corrupt" else "orders.order_purchase_timestamp")
    overlap = len(needed.intersection(columns))
    return {"id_precision": overlap / max(1, len(columns)), "id_recall": overlap / len(needed)}


def summary(records):
    return {
        k: round(statistics.mean(r[k] for r in records), 5)
        for k in ("accuracy", "agreement", "latency_ms", "id_precision", "id_recall", "cost_usd")
    }


async def evaluate(call, variant, question, expected):
    plan = local_plan(question)
    scores = []
    for _ in range(REPEATS):
        start = time.monotonic()
        answer, _ = await run(question, "English", None, call)
        elapsed = (time.monotonic() - start) * 1000
        verified = answer["status"] == "Verified"
        correct = verified and agree(answer["parts"][0]["sql"], expected)
        columns = answer.get("retrieved", [[]])[0]
        scores.append(
            {
                "accuracy": int(correct),
                "agreement": int(verified),
                "latency_ms": elapsed,
                "cost_usd": sum(c["cost_usd"] for c in answer["usage"]),
                **context_scores(columns, plan, variant),
            }
        )
    return {
        "question": question,
        "tier": difficulty(plan),
        **summary(scores),
        "latency_sd_ms": round(statistics.stdev(r["latency_ms"] for r in scores), 2),
    }


async def main():
    if {local_plan(q) for q in QUESTIONS} != HOLDOUT:
        raise ValueError("Frozen split mismatch")
    async with tools(uuid4()) as call:
        variant = (await call("get_schema"))["variant"]
        expected = reference(variant)
        results = [await evaluate(call, variant, q, rows) for q, rows in expected.items()]
    tiers = {str(k): summary([r for r in results if r["tier"] == k]) for k in range(1, 5)}
    report = {
        "snapshot": variant,
        "repetitions": REPEATS,
        "mode": os.getenv("FRONTIER_MODEL") or "local",
        "overall": summary(results),
        "tiers": tiers,
        "questions": results,
    }
    print(json.dumps(report))
    if any(
        report["overall"][metric] < float(os.getenv("MIN_" + metric.upper(), "1.0"))
        for metric in ("accuracy", "agreement")
    ):
        raise SystemExit("Benchmark regression")


if __name__ == "__main__":
    asyncio.run(main())
