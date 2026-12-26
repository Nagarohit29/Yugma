"""Copy account data from the original Yugma PostgreSQL instance. No disk export."""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from app.database import database

FIELDS = {
    "users": "id email first_name last_name password_hash google_sub language theme show_code revision created_at",
    "history": "id user_id session_id thread_id created_at question language resolved status result latency_ms flagged",
    "examples": "version user_id fingerprint example active",
}


def source():
    # A single PostgreSQL snapshot. Do not log account values or carry over bearer sessions or reset links.
    sql = (
        "SELECT json_build_object("
        + ",".join(
            f"'{table}',(SELECT json_agg(s) FROM (SELECT {fields.replace(' ', ',')} FROM accounts.{table} ORDER BY {fields.split()[0]}) s)"
            for table, fields in FIELDS.items()
        )
        + ")"
    )
    result = subprocess.run(
        ["docker", "exec", "yugma-db-1", "psql", "-U", "postgres", "-d", "yugma", "-Atc", sql],
        capture_output=True,
        check=True,
    )
    return {name: rows or [] for name, rows in json.loads(result.stdout).items()}


def normalize(row):
    clean = row.copy()
    if "created_at" in clean:
        clean["created_at"] = (
            datetime.fromisoformat(clean["created_at"]).astimezone(UTC).replace(tzinfo=None)
        )
    for key in ("result", "example"):
        if key in clean:
            clean[key] = json.dumps(clean[key])
    return clean


def create_chats(db, history):
    chats = {}
    for row in sorted(history, key=lambda r: r["created_at"]):
        key = (row["user_id"], row["thread_id"])
        chats[key] = (chats.get(key, (row["question"],))[0], row["created_at"])
    for keys, values in chats.items():
        db.execute("INSERT INTO chats(user_id,id,title,updated_at) VALUES (%s,%s,%s,%s)", keys + values)
    return len(chats)


def verify(db, table, fields, rows):
    keys = fields.split()
    primary = keys[0]
    stored = db.execute(f"SELECT {','.join(keys)} FROM {table}").fetchall()
    expected = {row[primary]: row for row in rows}
    if len(stored) != len(rows) or any(expected[row[primary]] != row for row in stored):
        changed = {k for row in stored for k in keys if row[k] != expected[row[primary]][k]}
        raise ValueError(f"Record verification failed in {table} fields {changed}")
    print(f"{table}: {len(stored)} verified")


def migrate(data, trial):
    with database() as db:
        if db.execute("SELECT id FROM users LIMIT 1").fetchone():
            raise ValueError("Migration requires an empty destination.")
        for table, fields in FIELDS.items():
            rows = [normalize(row) for row in data[table]]
            if table == "history":
                count = create_chats(db, rows)
                print(f"chats: {count}")
            columns = fields.split()
            sql = f"INSERT INTO {table} ({','.join(columns)}) VALUES ({','.join(['%s'] * len(columns))})"
            for row in rows:
                db.execute(sql, tuple(row[key] for key in columns))
            verify(
                db,
                table,
                fields,
                data[table]
                if table == "examples"
                else [
                    dict(row, created_at=datetime.fromisoformat(row["created_at"]))
                    for row in data[table]
                ],
            )
        if not trial and source() != data:
            raise ValueError("The source changed during the copy. Please retry.")
        if trial:
            db.connection.rollback()
            print("Trial rolled back.")


if __name__ == "__main__":
    os.environ["MYSQL_HOST"] = "127.0.0.1"
    os.environ["MYSQL_CA"] = str(Path(os.environ["LOCALAPPDATA"]) / "Yugma" / "mysql-ca.pem")
    migrate(source(), "--commit" not in sys.argv)
