import json
import os
import time
from uuid import UUID, uuid4

import langsmith
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator
from starlette.middleware.sessions import SessionMiddleware

from app.agents.bank import HOLDOUT, difficulty, fingerprint
from app.agents.client import tools, trace
from app.agents.graph import run
from app.agents.understanding import STARTERS
from app.api.auth import (
    ORIGIN,
    SECRET,
    SECURE,
    PasswordError,
    RateLimitExceeded,
    consume,
    current,
    database,
    router,
)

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
async def throttled(request, exc: RateLimitExceeded):
    seconds = exc.retry_after
    unit = "second" if seconds == 1 else "seconds"
    return JSONResponse(
        {"detail": f"Please wait {seconds} {unit} before trying again."},
        429,
        headers={"Retry-After": str(seconds)},
    )


@app.exception_handler(PasswordError)
async def password_error(request, exc: PasswordError):
    return JSONResponse({"detail": str(exc), "field": exc.field}, 400)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    if any(err["type"] == "weak_password" for err in exc.errors()):
        return JSONResponse(
            {
                "detail": "Use 8 to 128 characters and avoid common or repeated passwords.",
                "field": "password",
            },
            422,
        )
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
    uid = user["id"]
    with database() as db:
        records = db.execute(
            """SELECT id,question,language,thread_id,status,created_at,flagged FROM history
                         WHERE user_id=%s ORDER BY created_at DESC LIMIT 100""",
            (uid,),
        ).fetchall()
        chats = db.execute(
            """SELECT c.id,c.title,c.pinned,
                      (SELECT h.id FROM history h WHERE h.user_id=c.user_id AND h.thread_id=c.id
                       ORDER BY created_at DESC,id DESC LIMIT 1) AS entry_id
                      FROM chats c WHERE c.user_id=%s ORDER BY c.pinned DESC,c.updated_at DESC""",
            (uid,),
        ).fetchall()
        stats = db.execute(
            """SELECT COUNT(IF(created_at>=NOW()-INTERVAL 7 DAY,1,NULL)) AS week,
                        AVG(latency_ms) AS latency,
                        COUNT(IF(flagged OR status='Unresolved',1,NULL)) AS flagged,
                        AVG(IF(status IN ('Verified','Unresolved'),status='Verified',NULL)) AS agreement
                        FROM history WHERE user_id=%s""",
            (uid,),
        ).fetchone()
    return {
        "history": records,
        "chats": chats,
        "stats": stats,
        "starters": STARTERS,
        "frontier": bool(os.getenv("FRONTIER_MODEL")),
    }


def require_history(result):
    if not result:
        raise HTTPException(404, "Query not found.")
    return result


NOT_FOUND = {404: {"description": "History entry not found"}}


class ChatUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=100)
    pinned: StrictBool | None = None

    @model_validator(mode="after")
    def nonempty(self):
        if self.title is None and self.pinned is None:
            raise ValueError("Provide a chat title or pin setting")
        return self


@app.patch("/api/chats/{chat}", responses=NOT_FOUND)
def update_chat(chat: UUID, body: ChatUpdate, user=Depends(current)):
    with database() as db:
        require_history(
            db.execute(
                """UPDATE chats SET title=COALESCE(%s,title),pinned=COALESCE(%s,pinned)
            WHERE user_id=%s AND id=%s""",
                (body.title, body.pinned, user["id"], chat),
            ).rowcount
        )
    return {"ok": True}


@app.post("/api/chats/{chat}/delete", responses=NOT_FOUND)
def delete_chat(chat: UUID, user=Depends(current)):
    with database() as db:
        require_history(
            db.execute("DELETE FROM chats WHERE user_id=%s AND id=%s", (user["id"], chat)).rowcount
        )
    return {"ok": True}


@app.get("/api/history/{entry}", responses=NOT_FOUND)
def read_entry(entry: UUID, user=Depends(current)):
    with database() as db:
        row = db.execute(
            "SELECT id,question,thread_id,result,flagged FROM history WHERE user_id=%s AND id=%s",
            (user["id"], entry),
        ).fetchone()
        return require_history(row)


@app.post("/api/history/{entry}/flag", responses=NOT_FOUND)
def flag(entry: UUID, user=Depends(current)):
    with database() as db:
        keys = (user["id"], entry)
        require_history(
            db.execute(
                "UPDATE history SET flagged=NOT flagged WHERE user_id=%s AND id=%s", keys
            ).rowcount
        )
        return db.execute("SELECT flagged FROM history WHERE user_id=%s AND id=%s", keys).fetchone()


@app.get("/api/history/{entry}/thread", responses=NOT_FOUND)
def conversation(entry: UUID, user=Depends(current)):
    uid = user["id"]
    with database() as db:
        rows = db.execute(
            """SELECT id,question,thread_id,result,flagged FROM (
                   SELECT id,question,thread_id,result,flagged,created_at FROM history
                   WHERE user_id=%s AND thread_id=(SELECT thread_id FROM history WHERE user_id=%s AND id=%s)
                   ORDER BY (id=%s) DESC, created_at DESC, id LIMIT 100
               ) recent ORDER BY created_at, id""",
            (uid, uid, entry, entry),
        ).fetchall()
        return require_history(rows)


def remember(db, user, plan, thread):
    if plan is None or plan in HOLDOUT:
        return
    example = plan.example(difficulty(plan), "auto-agreed")
    db.execute(
        """INSERT INTO examples(user_id,thread_id,fingerprint,example) VALUES (%s,%s,%s,%s)
               ON DUPLICATE KEY UPDATE active=active""",
        (user["id"], thread, fingerprint(example["question"]), json.dumps(example)),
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
    with database() as db:
        prev = db.execute(
            """SELECT resolved FROM history WHERE user_id=%s AND session_id=%s AND thread_id=%s
                        AND status='Verified' ORDER BY created_at DESC LIMIT 1""",
            (user["id"], user["sid"], body.thread_id),
        ).fetchone()
        examples = db.execute(
            "SELECT example FROM examples WHERE user_id=%s AND active ORDER BY version DESC LIMIT 30",
            (user["id"],),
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
    with database() as db:
        entry = str(uuid4())
        db.execute(
            """INSERT INTO chats(user_id,id,title) VALUES (%s,%s,%s)
                   ON DUPLICATE KEY UPDATE updated_at=NOW(6)""",
            (user["id"], body.thread_id, body.question.strip()),
        )
        db.execute(
            """INSERT INTO history(id,user_id,session_id,thread_id,question,language,resolved,status,result,latency_ms)
                      VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (
                entry,
                user["id"],
                user["sid"],
                body.thread_id,
                body.question,
                result["language"],
                result["resolved"],
                result["status"],
                json.dumps(result),
                elapsed,
            ),
        )
        remember(db, user, plan, body.thread_id)
    return {
        "id": entry,
        "question": body.question,
        "thread_id": body.thread_id,
        "result": result,
        "flagged": False,
    }
