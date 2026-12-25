"""One-shot provisioning task. Only this container receives the admin connection."""

import csv
import json
import os
from pathlib import Path

import psycopg
from psycopg import sql

from app.catalog import MONEY, TABLES
from data.scripts.corrupt_data import corrupt_sql

RAW = Path("data/raw")
SAMPLE = os.getenv("SAMPLE_DATA") == "true"


def setup_roles(db):
    for role, var in [("yugma_readonly", "ANALYTICS_PASSWORD"), ("yugma_app", "APP_PASSWORD")]:
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)).fetchone():
            db.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(role), sql.Literal(os.environ[var])
                )
            )
    db.execute("ALTER ROLE yugma_readonly SET default_transaction_read_only=on")
    db.execute("ALTER ROLE yugma_readonly SET statement_timeout='8s'")
    db.execute(Path(__file__).with_name("accounts.sql").read_text())
    for table in ["history", "examples", "sessions"]:
        db.execute(f"ALTER TABLE accounts.{table} ENABLE ROW LEVEL SECURITY")
        db.execute(f"DROP POLICY IF EXISTS owner_policy ON accounts.{table}")
        db.execute(f"""CREATE POLICY owner_policy ON accounts.{table} TO yugma_app
            USING (user_id = NULLIF(current_setting('app.user_id', true),'')::uuid)
            WITH CHECK (user_id = NULLIF(current_setting('app.user_id', true),'')::uuid)""")


def sample(columns):
    # Tiny, entirely synthetic CI fixture using the public column contract.
    values = {
        "order_status": "delivered",
        "customer_state": "SP",
        "seller_state": "RJ",
        "price": "20.00",
        "freight_value": "4.5",
        "review_score": "4",
        "payment_type": "boleto",
        "payment_value": "24.50",
        "product_category_name": "books",
        "product_category_name_english": "books",
        "order_purchase_timestamp": "2018-01-15 17:50:00",
        "order_delivered_customer_date": "2018-01-24 11:30:00",
        "order_estimated_delivery_date": "2018-01-23 00:00:00",
    }
    for key in ["01", "02", "a1"]:
        values["order_purchase_timestamp"] = ("2017" if key == "a1" else "2018") + "-01-15 17:50:00"
        yield [values.get(c, key if c.endswith("_id") else None) for c in columns]


def load_table(db, table, names):
    columns = names.split()
    definitions = ", ".join(f"{c} numeric" if c in MONEY else f"{c} text" for c in columns)
    db.execute(f"CREATE TABLE clean.{table} ({definitions})")
    filename = (
        "product_category_name_translation.csv"
        if table == "categories"
        else f"olist_{table}_dataset.csv"
    )
    if SAMPLE:
        with db.cursor().copy(f"COPY clean.{table} FROM STDIN") as stream:
            for row in sample(columns):
                stream.write_row(row)
    else:
        path = RAW / filename
        with path.open(encoding="utf-8-sig") as source:
            if next(csv.reader(source)) != columns:
                raise ValueError(f"Schema drift detected: {table}")
        with (
            path.open("rb") as source,
            db.cursor().copy(f"COPY clean.{table} FROM STDIN WITH CSV HEADER") as stream,
        ):
            while chunk := source.read(1024 * 1024):
                stream.write(chunk)
    db.execute(corrupt_sql(table))
    publish(db, table, columns)


def publish(db, table, columns):
    for variant in ["clean", "corrupt"]:
        # Only the published snapshot is shared. Private rows require matching the signed user context.
        relation = f"{variant}.{table}"
        db.execute(f"ALTER TABLE {relation} ADD COLUMN owner_id uuid")
        db.execute(f"ALTER TABLE {relation} ENABLE ROW LEVEL SECURITY")
        db.execute(f"""CREATE POLICY snapshot ON {relation} TO yugma_readonly
            USING (owner_id IS NULL OR owner_id=NULLIF(current_setting('app.user_id',true),'')::uuid)""")
        db.execute(f"GRANT SELECT ON {relation} TO yugma_readonly")
        for col in columns:
            if col in ("order_id", "product_id", "customer_id", "seller_id"):
                db.execute(f"CREATE INDEX ON {relation} ({col})")
        db.execute(f"ANALYZE {relation}")
        count = db.execute(f"SELECT count(*) FROM {relation}").fetchone()[0]
        print(json.dumps({"variant": variant, "table": table, "rows": count}))


def main():
    with psycopg.connect(os.environ["ADMIN_URL"]) as db:
        db.execute("SELECT pg_advisory_xact_lock(8181)")
        setup_roles(db)
        db.execute("CREATE TABLE IF NOT EXISTS public.dataset_version (sample boolean NOT NULL)")
        row = db.execute("SELECT sample FROM public.dataset_version").fetchone()
        if row:
            if row[0] != SAMPLE:
                raise ValueError("Use a different Compose project for sample data.")
            return
        for schema in ("clean", "corrupt"):
            db.execute(f"CREATE SCHEMA {schema}")
            db.execute(f"GRANT USAGE ON SCHEMA {schema} TO yugma_readonly")
        for table, names in TABLES.items():
            load_table(db, table, names)
        db.execute("INSERT INTO public.dataset_version VALUES (%s)", (SAMPLE,))


if __name__ == "__main__":
    main()
