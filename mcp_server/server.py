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

from mcp.server.fastmcp import FastMCP
from pymysql.cursors import DictCursor
from starlette.responses import Response

from app.analytics import resolve
from app.catalog import TABLES, dictionary
from app.database import connect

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
    with connect("yugma_readonly", "ANALYTICS_PASSWORD", "yugma_" + DATASET) as db:
        db.execute("SET SESSION MAX_EXECUTION_TIME=%s", (TIMEOUT,))
        db.execute("START TRANSACTION READ ONLY")
        if db.execute("SELECT SUBSTRING_INDEX(CURRENT_USER(),'@',1)").fetchone()[0] != "yugma_readonly":
            raise PermissionError("Reader role required")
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
                ("yugma_" + DATASET, table),
            ).fetchall()
            types = dict(rows)
            if set(types) != set(cols):
                raise ValueError("Analytics schema has drifted")
            for col, details in cols.items():
                details["type"] = types[col]
    return schema


def capped(rows, limit):
    if len(rows) > limit:
        raise ValueError("Result too large to verify without truncation")
    return rows


def snapshot_sql(plan):
    """Adapt the compiled expression to the physical MySQL snapshot."""
    date = "orders.order_purchase_timestamp"
    if DATASET == "corrupt":
        date = """(CASE WHEN purchased_at LIKE '__/__/____%' THEN
            CONCAT(SUBSTR(purchased_at,7,4),'-',SUBSTR(purchased_at,4,2),'-',LEFT(purchased_at,2),SUBSTR(purchased_at,11))
            ELSE purchased_at END)"""
    statement = plan.sql(include_ties=True).replace("orders.date", date)
    if plan.group == "city":
        tables, joins = plan.sources()
        # Avoid repeated random index reads across the three large snapshot tables.
        if len(joins) >= 2:
            hints = " ".join(f"NO_JOIN_INDEX({name})" for name in tables)
            statement = statement.replace("SELECT ", f"SELECT /*+ {hints} */ ", 1)
    return statement


@mcp.tool()
def run_sql_query(query: str, user_id: UUID) -> dict[str, object]:
    """Execute an approved SQL expression against the current snapshot."""
    statement = snapshot_sql(resolve(query, "sql"))
    with connection(user_id) as db, db.cursor(DictCursor) as cur:
        cur.execute(f"SELECT * FROM ({statement}) AS result LIMIT {MAX_ROWS + 1}")
        rows = capped(cur.fetchall(), MAX_ROWS)
    if rows and rows[-1].get("last_peer", 0) > len(rows):
        rows[-1]["ties_omitted"] = rows[-1]["last_peer"] - len(rows)
    for row in rows:
        row.pop("last_peer", None)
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
        return {
            "rows": capped(json.loads(proc.stdout), MAX_ROWS),
            "executed": plan.python(include_ties=True),
        }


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
