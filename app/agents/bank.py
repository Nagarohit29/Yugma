"""Deterministic candidate set. Human approval is deliberately separate."""

import hashlib
from functools import cache

from app.analytics import Plan, base_plans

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


def difficulty(plan):
    joins = len(plan.sources()[1])
    return min(
        4,
        1
        + int(bool(plan.group))
        + min(1, joins)
        + int(bool(plan.status or plan.period) and bool(plan.group)),
    )


@cache
def candidates():
    output = []
    for tier in range(1, 5):
        pool = [
            p
            for p in base_plans()
            if difficulty(p) == tier
            and p not in HOLDOUT
            and (p.measure != "late" or p.status in ("", "delivered"))
            and p.status in ("", "delivered", "canceled", "shipped", "invoiced", "processing")
        ]
        pool.sort(key=lambda p: hashlib.sha256(p.question.encode()).hexdigest())
        output.extend(p.example(tier) for p in pool[:50])
    return output


NEGATIVES = [
    {
        "question": "Count unique customers",
        "avoid": "customer_id counts order accounts; use customer_unique_id",
        "polarity": "negative",
    },
    {
        "question": "Gross revenue",
        "avoid": "payment_value includes freight. Use price for item revenue.",
        "polarity": "negative",
    },
    {
        "question": "Units sold",
        "avoid": "order_item_id is a sequence, do not sum it.",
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
