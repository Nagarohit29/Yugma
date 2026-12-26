import os
import time
from uuid import UUID

import langsmith
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware

from app.agents.bank import HOLDOUT, difficulty, fingerprint
from app.agents.client import tools, trace
from app.agents.graph import run
from app.agents.understanding import STARTERS
from app.api.auth import ORIGIN, SECRET, SECURE, RateLimitExceeded, consume, current, database, router

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    SessionMiddleware, secret_key=SECRET, https_only=SECURE, max_age=600, session_cookie="oauth"
)
app.include_router(router, prefix="/api")


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.method not in ("GET", "HEAD"):
        if (
            request.headers.get("origin") != ORIGIN
            or request.headers.get("content-type", "").split(";")[0] != "application/json"
        ):
            return JSONResponse({"detail": "Invalid request origin or type."}, 403)
        length = request.headers.get("content-length", "")
        if not length.isdigit() or int(length) > 16384:
            return JSONResponse({"detail": "Request too large."}, 413)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RateLimitExceeded)
async def throttled(request, exc):
    return JSONResponse(
        {"detail": "Please wait a moment before trying again."}, 429, headers={"Retry-After": "30"}
    )


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "Please check the required fields and their length."}, 422)


@app.get("/api/health")
def health():
    with database() as db:
        db.execute("SELECT 1")
    return {"ready": True}


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=500, pattern=r"\S")
    thread_id: UUID


@app.get("/api/history")
def history(user=Depends(current)):
    with database(user["id"]) as db:
        records = db.execute("""SELECT id,question,language,thread_id,status,created_at,flagged FROM history
                         ORDER BY created_at DESC LIMIT 100""").fetchall()
        stats = db.execute("""SELECT count(*) FILTER(WHERE created_at>=now()-interval '7 days') AS week,
                        avg(latency_ms) AS latency,
                        count(*) FILTER(WHERE flagged OR status='Unresolved') AS flagged,
                        avg((status='Verified')::int) FILTER(WHERE status IN ('Verified','Unresolved')) AS agreement
                        FROM history""").fetchone()
    return {
        "history": records,
        "stats": stats,
        "starters": STARTERS,
        "frontier": bool(os.getenv("FRONTIER_MODEL")),
    }


@app.get("/api/history/{entry}", responses={404: {"description": "History entry not found"}})
def read_entry(entry: UUID, user=Depends(current)):
    with database(user["id"]) as db:
        row = db.execute(
            "SELECT id,question,thread_id,result,flagged FROM history WHERE id=%s", (entry,)
        ).fetchone()
        if not row:
            raise HTTPException(404, "Query not found.")
        return row


@app.post("/api/history/{entry}/flag", responses={404: {"description": "History entry not found"}})
def flag(entry: UUID, user=Depends(current)):
    with database(user["id"]) as db:
        row = db.execute(
            "UPDATE history SET flagged=NOT flagged WHERE id=%s RETURNING flagged", (entry,)
        ).fetchone()
        if not row:
            raise HTTPException(404, "Query not found.")
        return row


@app.get("/api/history/{entry}/thread", responses={404: {"description": "History entry not found"}})
def conversation(entry: UUID, user=Depends(current)):
    """Restore the selected answer with nearby context, scoped to its owner by RLS."""
    with database(user["id"]) as db:
        rows = db.execute(
            """SELECT id,question,thread_id,result,flagged FROM (
                   SELECT id,question,thread_id,result,flagged,created_at FROM history
                   WHERE thread_id=(SELECT thread_id FROM history WHERE id=%s)
                   ORDER BY (id=%s) DESC, created_at DESC, id LIMIT 100
               ) recent ORDER BY created_at, id""",
            (entry, entry),
        ).fetchall()
        if not rows:
            raise HTTPException(404, "Query not found.")
        return rows


def remember(db, user, plan):
    if plan is None or plan in HOLDOUT:
        return
    example = plan.example(difficulty(plan), "auto-agreed")
    db.execute(
        """INSERT INTO examples(user_id,fingerprint,example) VALUES (%s,%s,%s)
               ON CONFLICT DO NOTHING""",
        (user["id"], fingerprint(example["question"]), Jsonb(example)),
    )


@app.post(
    "/api/query",
    responses={
        503: {"description": "Analytics service unavailable"},
        429: {"description": "Rate limit exceeded"},
    },
)
async def query(body: Question, user=Depends(current)):
    start = time.monotonic()
    consume("query" + str(user["id"]), 10, 6)
    with database(user["id"]) as db:
        prev = db.execute(
            """SELECT resolved FROM history WHERE session_id=%s AND thread_id=%s
                        AND status='Verified' ORDER BY created_at DESC LIMIT 1""",
            (user["sid"], body.thread_id),
        ).fetchone()
        examples = db.execute(
            "SELECT example FROM examples WHERE active ORDER BY version DESC LIMIT 30"
        ).fetchall()
    try:
        with langsmith.tracing_context(enabled=False):
            async with tools(user["id"]) as call:
                result, plan = await run(
                    body.question.strip(),
                    user["language"],
                    prev and prev["resolved"],
                    call,
                    [e["example"] for e in examples],
                )
    except (ExceptionGroup, RuntimeError, ValueError, OSError) as exc:
        print('{"event":"analytics_unavailable","kind":"' + type(exc).__name__ + '"}')
        raise HTTPException(
            503, "The analytics service could not verify this request. Please retry."
        ) from None
    elapsed = round((time.monotonic() - start) * 1000)
    trace(result["status"], elapsed, result["usage"])
    with database(user["id"]) as db:
        row = db.execute(
            """INSERT INTO history(user_id,session_id,thread_id,question,language,resolved,status,result,latency_ms)
                      VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id,question,thread_id,result,flagged""",
            (
                user["id"],
                user["sid"],
                body.thread_id,
                body.question,
                result["language"],
                result["resolved"],
                result["status"],
                Jsonb(result),
                elapsed,
            ),
        ).fetchone()
        remember(db, user, plan)
    return row
