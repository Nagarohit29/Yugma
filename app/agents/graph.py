"""Bounded dual-path graph. No execution tools are passed to language agents."""

import asyncio
import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.client import Frontier, redact
from app.agents.retrieval import index
from app.agents.understanding import (
    Clarify,
    local_explanation,
    local_plan,
    product_dates,
    split_query,
    understand,
)
from app.analytics import MEASURES, Plan, dimensions, plans
from app.verification import agree


class State(TypedDict, total=False):
    question: str
    resolved: str
    language: str
    parts: list
    combination: str
    contexts: list
    attempt: int
    sql: list
    python: list
    result: dict


async def select_plan(frontier, path, part, context, retry):
    if not frontier.model:
        return local_plan(part)
    examples = [
        {k: ex[k] for k in ("question", "plan", "sql" if path == "sql" else "pandas")}
        for ex in context.get("examples", [])
    ]
    prompt = (
        f"Independently plan a {path} aggregate. Return JSON {{measure,group,period,status,top}}. "
        "Use empty strings for absent filters or grouping and 10 for default top. Use only one of year (2016,2017,2018) or order status. "
        "Top may be 1,5,10. Return {} if unsupported. Allowed measures and groups: "
        + json.dumps({m: dimensions(m) for m in MEASURES})
    )
    data = {"question": part, "context": {**context, "examples": examples}, "prior_attempt": retry}
    obj = await frontier.ask(path, prompt, data)
    try:
        candidate = Plan(**obj)
        if candidate in plans() and type(candidate.top) is int:
            return candidate
    except TypeError:
        pass
    raise Clarify("That aggregate is outside the supported data operations.")


def combine(parts, kind, side):
    if kind == "list":
        return [r for part in parts for r in part[side]]
    a, b = [part[side] for part in parts]
    if len(a) != 1 or len(b) != 1 or "label" in a[0] or "label" in b[0]:
        raise Clarify("Year comparisons need a single total for each year.")
    left, right = a[0]["value"], b[0]["value"]
    return [{"value": left - right if side == "sql" else sum([left, -right])}]


def require_results(rows, other, measure):
    if rows != other or (rows and rows != [{"value": None}]):
        return
    if measure == "bestsellers":
        raise product_dates("There are no recorded item sales for that period.")
    raise Clarify("No matching data for this measure. Choose another period or filter.")


def verify(state, tolerance):
    pairs = []
    same = True
    for left, right in zip(state["sql"], state["python"], strict=True):
        rows, other = left["rows"], right["rows"]
        require_results(rows, other, left["plan"].measure)
        matched = left["plan"] == right["plan"] and agree(rows, other, tolerance)
        same = same and matched
        pairs.append(
            {
                "question": left["part"],
                "measure": left["plan"].measure,
                "group": left["plan"].group,
                "period": left["plan"].period,
                "order_status": left["plan"].status,
                "sql": rows,
                "python": other,
                "sql_code": left["code"],
                "python_code": right["code"],
                "matched": matched,
            }
        )
    summary = None
    if same:
        a = combine(pairs, state["combination"], "sql")
        b = combine(pairs, state["combination"], "python")
        same = agree(a, b, tolerance)
        if state["combination"] == "difference":
            if len({part["measure"] for part in pairs}) != 1:
                raise Clarify("Compare the same measure in both years.")
            summary = {"sql": a, "python": b}
    return {
        "status": "Verified" if same else "Unresolved",
        "parts": pairs,
        "difference": summary,
        "attempts": state["attempt"] + 1,
    }


@dataclass
class Workflow:
    question: str
    language: str
    previous: str | None
    call: Callable
    auto: tuple | list
    frontier: Frontier
    retrieve: bool
    retries: int
    tolerance: float

    async def prepare(self, s):
        question, language, previous, frontier = (
            self.question,
            self.language,
            self.previous,
            self.frontier,
        )
        text, detected = await understand(question, previous, frontier)
        parts, combination = split_query(text)
        print(json.dumps({"event": "restatement", "resolved": redact(text), "followup": bool(previous)}))
        return {
            "resolved": text,
            "parts": parts,
            "combination": combination,
            "language": detected if language == "Match" else language,
        }

    async def search(self, s):
        call, auto, frontier, retrieve = self.call, self.auto, self.frontier, self.retrieve
        schema = await call("get_schema")
        engine = index(json.dumps(schema, sort_keys=True))
        contexts = []
        for part in s["parts"]:
            ctx = engine.search(part, auto) if retrieve else {}
            if frontier.model and retrieve:
                grade = await frontier.ask(
                    "relevance",
                    "Return {keep:[zero-based indexes]} for relevant examples only.",
                    {"question": part, "examples": [ex["question"] for ex in ctx["examples"]]},
                )
                ctx["examples"] = [
                    ex for i, ex in enumerate(ctx["examples"]) if i in grade.get("keep", [])
                ]
            contexts.append(ctx)
        return {"contexts": contexts}

    async def path(self, s, name):
        call, frontier = self.call, self.frontier
        out = []
        for i, part in enumerate(s["parts"]):
            retry = s[name][i]["code"] if s["attempt"] else None
            plan = await select_plan(frontier, name, part, s["contexts"][i], retry)
            code = getattr(plan, name)()
            data = (
                await call("run_sql_query", query=code)
                if name == "sql"
                else await call("run_python_query", code=code)
            )
            out.append(
                {"part": part, "plan": plan, "code": data.get("executed", code), "rows": data["rows"]}
            )
        return {name: out}

    async def sql(self, s):
        return await self.path(s, "sql")

    async def pandas(self, s):
        return await self.path(s, "python")

    def route(self, s):
        if s["result"]["status"] == "Verified":
            return "explain"
        return "repair" if s["attempt"] < self.retries else END

    async def explain(self, s):
        frontier, question = self.frontier, self.question
        result = s["result"]
        selected = [a["plan"] for a in s["sql"]]
        caption = local_explanation(selected, s["language"])
        if frontier.model:
            msg = await frontier.ask(
                "explanation",
                "Return {caption} in the requested language, describing just the measures. No numbers or claims about values.",
                {
                    "language": s["language"],
                    "question": question,
                    "measures": [p.question for p in selected],
                },
            )
            text = msg.get("caption")
            if isinstance(text, str) and len(text) <= 250 and not any(c.isdigit() for c in text):
                caption = text
        return {"result": {**result, "explanation": caption}}

    def graph(self):
        g = StateGraph(State)
        for name, node in [
            ("understand", self.prepare),
            ("retrieve", self.search),
            ("sql", self.sql),
            ("python", self.pandas),
            ("verify", lambda s: {"result": verify(s, self.tolerance)}),
            ("repair", lambda s: {"attempt": s["attempt"] + 1}),
            ("explain", self.explain),
        ]:
            g.add_node(name, node)
        g.add_edge(START, "understand")
        g.add_edge("understand", "retrieve")
        for source in ("retrieve", "repair"):
            g.add_edge(source, "sql")
            g.add_edge(source, "python")
        g.add_edge(["sql", "python"], "verify")
        g.add_conditional_edges("verify", self.route)
        g.add_edge("explain", END)

        return g.compile()


async def run(question, language, previous, call, auto=(), frontier=None, retrieve=True):
    frontier = frontier or Frontier()
    retries = int(os.getenv("MAX_REPAIRS", "2"))
    tolerance = float(os.getenv("NUMERIC_TOLERANCE", "0.005"))
    if not 0 <= retries <= 3 or not 0 <= tolerance < 1:
        raise ValueError("Invalid verification settings")
    workflow = Workflow(question, language, previous, call, auto, frontier, retrieve, retries, tolerance)
    try:
        state = await asyncio.wait_for(
            workflow.graph().ainvoke(
                {"question": question, "attempt": 0}, config={"recursion_limit": 24}
            ),
            timeout=100,
        )
    except Clarify as exc:
        return {
            "status": "Clarification",
            "explanation": str(exc),
            "choices": exc.choices,
            "calendar": exc.calendar,
            "parts": [],
            "usage": frontier.metrics,
            "language": "English" if language == "Match" else language,
            "resolved": "",
        }, None
    result = state["result"]
    sample = None
    if result["status"] == "Verified" and len(state["parts"]) == 1:
        sample = state["sql"][0]["plan"]
    if result["status"] == "Unresolved":
        result["explanation"] = "The paths still disagree. Both results are shown for review."
    result.update(
        resolved=state["resolved"],
        language=state["language"],
        usage=frontier.metrics,
        retrieved=[list(c.get("columns", {})) for c in state["contexts"]],
    )
    return result, sample
