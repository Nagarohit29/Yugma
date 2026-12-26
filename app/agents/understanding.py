"""Offline, deliberately conservative vocabulary for running without a model."""

import re
from calendar import month_abbr, month_name

from app.analytics import FIRST_SALE, LAST_SALE, Plan, plans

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
    "Top 5 products in 2018",
    "Revenue by state, Q3",
    "Late delivery %, Nov",
    "Most 1-star categories",
    "Top 5 categories",
    "Revenue in 2018 vs 2017",
]
BY_NAME = {p.question.lower(): p for p in plans()}
SUPPORTED = frozenset(plans())
MONTHS = {name.lower(): i for names in (month_abbr, month_name) for i, name in enumerate(names) if i}
PRODUCTS = r"(?:top (?:5 )?|highest[- ]selling |best[- ]selling )products?"


class Clarify(ValueError):
    def __init__(self, message, choices=(), calendar=None):
        super().__init__(message)
        self.choices = choices
        self.calendar = calendar


def product_dates(reason):
    return Clarify(
        reason
        + " Choose a historical day to compare the five best-selling products, or select a full year.",
        ["Top 5 products in 2017", "Top 5 products in 2018"],
        {"min": FIRST_SALE.isoformat(), "max": LAST_SALE.isoformat()},
    )


def snapshot_choices(text):
    if re.search(r"\b" + PRODUCTS + r" (?:today|yesterday)$", text.strip(" .?!"), re.IGNORECASE):
        return product_dates("Olist has no live sales.")
    return Clarify("Olist is a frozen 2016–2018 snapshot. Choose a year in that range.")


def normalize_period(text):
    match = re.fullmatch(r"(.+?)(?:, *| in | on )(q[1-4]|[a-z]{3,9})(?: (201[678]))?", text)
    if not match:
        return text
    metric, token, year = match.groups()
    if not (
        re.fullmatch(PRODUCTS, metric)
        or LOOKUP.get(metric.removesuffix(" by state")) in {"orders", "revenue", "units", "late"}
    ):
        return text
    if token in MONTHS:
        suffix = f"{MONTHS[token]:02}"
    elif re.fullmatch(r"q[1-4]", token):
        suffix = token.upper()
    else:
        return text
    if year:
        return f"{metric} in {year}-{suffix}"
    # Use only months with orders. The final quarter of available sales is partial.
    years = ["2017"]
    if suffix in ("10", "Q4"):
        years.insert(0, "2016")
    if suffix <= "08" or suffix in ("Q1", "Q2", "Q3"):
        years.append("2018")
    choices = [
        f"{metric.capitalize()} in {suffix} {y}"
        if suffix.startswith("Q")
        else f"{metric.capitalize()} in {month_name[int(suffix)]} {y}"
        for y in years
    ]
    raise Clarify("Choose a year for this period. The sales snapshot ends in September 2018.", choices)


def ranked_plan(text):
    metric, _, period = text.replace(" on ", " in ").partition(" in ")
    if re.fullmatch(PRODUCTS, metric):
        return Plan("bestsellers", "product", period, top=5)
    if metric in ("most 1-star categories", "most one-star categories"):
        return Plan("one_star", "category", period, top=5)
    return None


def local_plan(text):
    text = text.lower().strip(" .?!")
    if text in BY_NAME:
        return BY_NAME[text]
    text = re.sub(r"^(show me |what (was|is|were) (our |the )?)", "", text)
    text = re.sub(r" (did we have|were there|are there)$", "", text)
    text = normalize_period(text)
    ranked = ranked_plan(text)
    if ranked in SUPPORTED:
        return ranked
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
        dimension, _, status_filter = suffix.partition(" for ")
        status = status_filter.removesuffix(" orders")
        group_text, _, year = dimension.partition(" in ")
        group = group_text.removeprefix(" by ")
        plan = Plan(measure, group, year, status)
        if plan in SUPPORTED and suffix == plan_suffix(plan):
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
        raise snapshot_choices(text)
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


def followup(base, part):
    if part.startswith("by "):
        metric, _, period = base.partition(" in ")
        return metric.partition(" by ")[0] + " " + part + (" in " + period if period else "")
    date = re.search(r"\b201[678](?=-\d{2}-\d{2}$|$)", base)
    if date:
        return base[: date.start()] + part + base[date.end() :]
    return base + " in " + part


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
        if len(split_query(previous)[0]) > 1:
            raise Clarify("Which measure and period should I use for the follow-up?")
        return followup(previous.strip(" .?!"), follow.group(1).lower()), "English"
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
