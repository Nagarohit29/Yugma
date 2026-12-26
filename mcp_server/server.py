"""Isolated, authenticated Streamable HTTP MCP service for both paths."""

import json
import os
import secrets
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import asdict
from functools import lru_cache
from threading import BoundedSemaphore
from uuid import UUID

import psycopg
from mcp.server.fastmcp import FastMCP
from psycopg.rows import dict_row
from starlette.responses import Response

from app.analytics import resolve
from app.catalog import TABLES, dictionary

mcp = FastMCP("Yugma", host="0.0.0.0", stateless_http=True, json_response=True, log_level="WARNING")
DATASET = os.getenv("DATASET", "clean")
MAX_ROWS = int(os.getenv("MAX_ROWS", "100"))
INPUT_CAP = int(os.getenv("INPUT_CAP", "200000"))
TIMEOUT = int(os.getenv("QUERY_TIMEOUT_MS", "8000"))
if DATASET not in ("clean", "corrupt") or not 1 <= MAX_ROWS <= 1000 or not 1 <= TIMEOUT <= 30000:
    raise ValueError("Invalid database settings")
workers = BoundedSemaphore(2)


@contextmanager
def connection(user_id: UUID):
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=4) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        if db.execute("SELECT current_user").fetchone()[0] != "yugma_readonly":
            raise PermissionError("Reader role required")
        db.execute(
            "SELECT set_config('app.user_id', %s, true), set_config('statement_timeout', %s, true)",
            (str(user_id), str(TIMEOUT)),
        )
        db.execute(f"SET LOCAL search_path = pg_catalog, {DATASET}")
        yield db


@mcp.tool()
def list_tables() -> list[str]:
    """Return only analytics tables."""
    return list(TABLES)


@mcp.tool()
@lru_cache(maxsize=1)
def get_schema() -> dict[str, object]:
    """Live schema contract including join paths, descriptions and illustrative literals."""
    schema = dictionary(DATASET)
    with connection(UUID(int=0)) as db:
        for table, cols in schema["tables"].items():
            rows = db.execute(
                """SELECT column_name,data_type FROM information_schema.columns
                              WHERE table_schema=%s AND table_name=%s""",
                (DATASET, table),
            ).fetchall()
            types = dict(rows)
            if set(types) - {"owner_id"} != set(cols):
                raise ValueError("Analytics schema has drifted")
            for col, details in cols.items():
                details["type"] = types[col]
    return schema


def capped(rows, limit):
    if len(rows) > limit:
        raise ValueError("Result too large to verify without truncation")
    return rows


@mcp.tool()
def run_sql_query(query: str, user_id: UUID) -> dict[str, object]:
    """Execute an approved SQL expression against the current snapshot."""
    plan = resolve(query, "sql")
    date = "orders.order_purchase_timestamp"
    if DATASET == "corrupt":
        date = """(CASE WHEN purchased_at LIKE '__/__/____%' THEN
            to_char(to_timestamp(purchased_at,'DD/MM/YYYY HH24:MI:SS'),'YYYY-MM-DD HH24:MI:SS')
            ELSE purchased_at END)"""
    statement = plan.sql().replace("orders.date", date)
    with connection(user_id) as db, db.cursor(row_factory=dict_row) as cur:
        cur.execute(f"SELECT * FROM ({statement}) AS result LIMIT {MAX_ROWS + 1}")
        rows = capped(cur.fetchall(), MAX_ROWS)
    for row in rows:
        for key in ("value", "revenue"):
            if row.get(key) is not None:
                row[key] = float(row[key])
    return {"executed": statement, "rows": rows}


def project(db, plan):
    tables = {}
    for name, cols in plan.sources()[0].items():
        columns = sorted(cols)
        projection = list(columns)
        if "date" in columns:
            i = columns.index("date")
            projection[i] = "order_purchase_timestamp" if DATASET == "clean" else "purchased_at"
            if DATASET == "corrupt":
                columns[i] = "purchased_at"
        cur = db.execute(f"SELECT {','.join(projection)} FROM {name} LIMIT {INPUT_CAP + 1}")
        tables[name] = {"columns": columns, "rows": capped(cur.fetchall(), INPUT_CAP)}
    return tables


@mcp.tool()
def run_python_query(code: str, user_id: UUID) -> dict[str, object]:
    """Compile a known Pandas expression to built-in operations, never eval code."""
    plan = resolve(code, "python")
    with workers:
        with connection(user_id) as db:
            tables = project(db, plan)
        payload = json.dumps({"plan": asdict(plan), "tables": tables}, default=str).encode()
        if len(payload) > 64 * 1024**2:
            raise ValueError("Input too large")
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "mcp_server.worker"],
            input=payload,
            capture_output=True,
            timeout=12,
            check=True,
            env={"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "PYTHONUTF8": "1"},
        )
        return {"rows": capped(json.loads(proc.stdout), MAX_ROWS)}


service = mcp.streamable_http_app()


async def app(scope, receive, send):
    if scope["type"] == "http":
        expected = os.environ["MCP_SECRET"]
        authorization = dict(scope["headers"]).get(b"authorization", b"")
        if len(expected) < 32 or not secrets.compare_digest(
            authorization, ("Bearer " + expected).encode()
        ):
            return await Response(status_code=401)(scope, receive, send)
    return await service(scope, receive, send)
