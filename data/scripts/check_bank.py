"""Run inside the private MCP container, emitting no user records."""

import json
import subprocess
from uuid import UUID

import psycopg

from app.agents.bank import candidates
from app.verification import agree
from mcp_server.server import DATASET, run_python_query, run_sql_query


def main():
    failed = []
    for i, example in enumerate(candidates()):
        try:
            left = run_sql_query(example["sql"], UUID(int=0))
            right = run_python_query(example["pandas"], UUID(int=0))
            matched = agree(left["rows"], right["rows"])
        except (psycopg.Error, ValueError, subprocess.SubprocessError) as exc:
            print(json.dumps({"failure": type(exc).__name__}))
            matched = False
        if not matched:
            failed.append(example["question"])
        if i % 10 == 9 or i + 1 == len(candidates()):
            print(json.dumps({"dataset": DATASET, "checked": i + 1, "failed": failed}))
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
