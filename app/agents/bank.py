"""Deterministic candidate set. Human approval is deliberately separate."""

import hashlib
from dataclasses import replace
from functools import cache

from app.analytics import DELIVERED_METRICS, DELIVERED_ONLY, Plan, base_plans

HOLDOUT = frozenset(
    {
        Plan("orders"),
        Plan("revenue"),
        Plan("units", "category", top=5),
        Plan("revenue", "state", "2018"),
        Plan("orders", "year"),
        Plan("rating", "state", "2017"),
        Plan("payments", "payment type"),
        Plan("late", "state", "2018"),
    }
)


# Freeze the original draw independently of the current evaluation definitions.
SEED_EXCLUSIONS = frozenset(
    replace(p, measure="item_value", status="") if p.measure == "revenue" else p for p in HOLDOUT
)


def difficulty(plan):
    joins = len(plan.sources()[1])
    filtered = bool(plan.period or (plan.status and plan.measure not in DELIVERED_ONLY))
    return 1 + bool(plan.group) + bool(joins) + (filtered and bool(plan.group))


def review_plan(seed):
    """Apply the selected definitions after sampling so review numbers stay stable."""
    if seed.measure == "price" and seed.status == "delivered":
        return replace(seed, measure=DELIVERED_METRICS[seed.measure])
    if seed.measure != "units_ordered":
        return seed
    if seed.status == "delivered" and not seed.group:
        # The former delivered-only total now duplicates "Units sold".
        return Plan("units_ordered")
    if seed.status in ("", "delivered") and seed.group != "status":
        return replace(seed, measure="units")
    return seed


def revise_grouping(plan):
    """Use the sampled filter, but rank a dimension that can vary within it."""
    if plan.measure == "rating" and plan.group == "score":
        return replace(plan, measure="reviews", top=5)
    if plan.group == "year" and plan.period:
        if plan.period == "2018":
            # The top month and the top ten months already occur elsewhere in the bank.
            return replace(plan, group="month", top=5)
        return replace(plan, group="state")
    if plan.group == "status" and plan.status:
        by_month = plan.measure == "price" or (plan.measure == "orders" and plan.top == 10)
        return replace(plan, group="month" if by_month else "state")
    return plan


def review_order(seed):
    # Hash the original wording so revised definitions never reshuffle review IDs.
    key = seed.question.replace("Units ordered", "Units sold")
    key = key.replace("Recorded item value", "Revenue")
    key = key.replace("by city and state", "by city")
    return hashlib.sha256(key.encode()).digest()


def money_scope(plan, sampled):
    if plan.measure not in ("item_value", "freight"):
        return plan
    delivered = replace(plan, status="delivered")
    # Preserve both questions when a delivered version is already in the sample.
    if plan.status == "delivered" or (
        plan.measure == "item_value"
        and not plan.status
        and plan.group != "status"
        and delivered not in sampled
    ):
        return replace(plan, measure=DELIVERED_METRICS[plan.measure])
    return plan


@cache
def candidates():
    sampled = []
    for tier in range(1, 5):
        pool = [
            p
            for p in base_plans()
            if difficulty(p) == tier
            and review_plan(p) not in SEED_EXCLUSIONS
            and (p.measure != "late" or p.status in ("", "delivered"))
            and p.status in ("", "delivered", "canceled", "shipped", "invoiced", "processing")
        ]
        pool.sort(key=review_order)
        sampled.extend(revise_grouping(review_plan(seed)) for seed in pool[:50])
    revised = (money_scope(p, sampled) for p in sampled)
    return [plan.example(difficulty(plan)) for plan in revised]


NEGATIVES = [
    {
        "question": "Count unique customers",
        "avoid": "customer_id counts order accounts; use customer_unique_id",
        "polarity": "negative",
    },
    {
        "question": "Gross revenue",
        "avoid": "Sum delivered item prices for revenue. Recorded item value includes all statuses by default. Exclude freight from both.",
        "polarity": "negative",
    },
    {
        "question": "Units sold",
        "avoid": "Count delivered item rows for sales. Units ordered include all statuses by default. Do not sum order_item_id.",
        "polarity": "negative",
    },
    {
        "question": "Average rating by state",
        "avoid": "Joining reviews to items repeats reviews.",
        "polarity": "negative",
    },
]


def fingerprint(question):
    return hashlib.sha256(" ".join(question.lower().split()).encode()).hexdigest()
