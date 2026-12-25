"""Offline, deliberately conservative vocabulary for running without a model."""

import re

from app.analytics import Plan, plans

ALIASES = {
    "orders": [
        "order count",
        "orders",
        "how many orders",
        "number of orders",
        "total orders",
        "count orders",
    ],
    "customers": ["unique customers", "customers", "how many customers", "total customers"],
    "revenue": ["revenue", "sales", "total sales", "total revenue", "gross revenue", "revenue in brl"],
    "freight": ["freight", "shipping fees", "shipping fees in brl"],
    "units": ["units sold", "units", "items sold"],
    "price": ["average price", "average item price", "average item price in brl"],
    "rating": ["average review score", "average rating", "rating"],
    "late": ["late deliveries", "late delivery percentage", "late delivery %"],
    "payments": ["payments", "payments in brl", "total payments"],
}
LOOKUP = {alias: measure for measure, aliases in ALIASES.items() for alias in aliases}


def plan_suffix(plan):
    group = f" by {plan.group}" if plan.group else ""
    period = f" in {plan.period}" if plan.period else ""
    status = f" for {plan.status} orders" if plan.status else ""
    return group + period + status


STARTERS = [
    "How many orders?",
    "Revenue by state in 2018",
    "Top 5 categories",
    "Orders by month",
    "Average rating by state",
    "Revenue in 2018 vs 2017",
]
BY_NAME = {p.question.lower(): p for p in plans()}


class Clarify(ValueError):
    pass


def local_plan(text):
    text = text.lower().strip(" .?!")
    if text in BY_NAME:
        return BY_NAME[text]
    text = re.sub(r"^(show me |what (was|is|were) (our |the )?)", "", text)
    text = re.sub(r" (did we have|were there|are there)$", "", text)
    popular = re.fullmatch(
        r"top (1 |5 |10 )?(products?|categories|sellers?|states?)(?: in (201[678]))?", text
    )
    if popular:
        n, dim, year = popular.groups()
        group = "category" if dim == "categories" else dim.rstrip("s")
        return Plan("revenue" if group == "state" else "units", group, year or "", top=int(n or 5))
    for alias, measure in LOOKUP.items():
        if not text.startswith(alias):
            continue
        suffix = text[len(alias) :]
        tokens = suffix.split(" for ", 1)
        status = tokens[1].removesuffix(" orders") if len(tokens) > 1 else ""
        group_year = tokens[0].split(" in ", 1)
        group = group_year[0].removeprefix(" by ")
        year = group_year[1] if len(group_year) > 1 else ""
        plan = Plan(measure, group, year, status)
        if plan in plans() and suffix == plan_suffix(plan):
            return plan
    raise Clarify(
        "Try a supported measure such as revenue, orders, units sold or average rating, optionally by state, month or year."
    )


def split_query(text):
    if re.search(
        r"\b(today|yesterday|this (week|year|month)|last (month|year|week)|current|latest)\b",
        text,
        re.IGNORECASE,
    ):
        raise Clarify("Olist is a frozen 2016–2018 snapshot. Choose a year in that range.")
    text = text.strip(" .?!")
    match = re.fullmatch(
        r"(.+) in (201[678]) (?:vs\.?|versus|compared to) (201[678])", text, re.IGNORECASE
    )
    if match:
        metric, a, b = match.groups()
        return [f"{metric} in {a}", f"{metric} in {b}"], "difference"
    parts = [p.strip() for p in re.split(r" and |;", " ".join(text.split()), flags=re.IGNORECASE)]
    if len(parts) > 3 or not all(parts) or len(set(parts)) != len(parts):
        raise Clarify("Ask up to three separate questions at a time.")
    return parts, "list"


async def understand(text, previous, frontier):
    if frontier.model:
        parsed = await frontier.ask(
            "understand",
            "Restate the e-commerce analytics question in English, resolving references using the previous question. "
            "For requests outside this domain or ambiguous requests set english to null. Return {english,language}. "
            "language must be English, Telugu, Tamil or Hindi. Preserve time expressions.",
            {"text": text, "previous": previous},
        )
        resolved = parsed.get("english")
        if not resolved or not isinstance(resolved, str) or len(resolved) > 500:
            raise Clarify("Please clarify your Olist analytics question.")
        return resolved, parsed.get("language", "English")
    follow = re.fullmatch(
        r"(?:what about |how about |and |that )?(?:in )?(201[678]|by [a-z ]+)[?.]?", text, re.IGNORECASE
    )
    if follow and previous:
        base = re.sub(r" in 201[678]$", "", previous, flags=re.IGNORECASE)
        part = follow.group(1)
        if part.startswith("by "):
            return re.sub(r" by [a-z ]+$", "", base, flags=re.IGNORECASE) + " " + part, "English"
        return base + " in " + part, "English"
    return text, "English"


def local_explanation(plans_used, language):
    if language == "Match":
        language = "English"
    if language == "English":
        return " · ".join(p.question for p in plans_used)
    return {
        "Telugu": "రెండు పద్ధతుల్లో ఫలితాలు సరిపోలాయి.",
        "Tamil": "இரண்டு வழிகளிலும் முடிவுகள் பொருந்துகின்றன.",
        "Hindi": "दोनों तरीकों के परिणाम मेल खाते हैं।",
    }.get(language, "Results agree.")
