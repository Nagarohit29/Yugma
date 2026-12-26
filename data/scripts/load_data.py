"""One-shot provisioning task. Only this container receives the admin connection."""

import csv
import json
import os
from itertools import batched
from pathlib import Path

from app.catalog import MONEY, TABLES
from app.database import admin
from data.scripts.corrupt_data import corrupt_sql

RAW = Path("data/raw")
SAMPLE = os.getenv("SAMPLE_DATA") == "true"


def setup_roles(db):
    from data.scripts.provision import statements

    for statement in statements():
        db.execute(statement)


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


def source_rows(table, columns):
    if SAMPLE:
        yield from sample(columns)
        return
    filename = (
        "product_category_name_translation.csv"
        if table == "categories"
        else f"olist_{table}_dataset.csv"
    )
    with (RAW / filename).open(encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source)
        if next(reader) != columns:
            raise ValueError(f"Schema drift detected: {table}")
        for row in reader:
            yield tuple(v or None for v in row)


def field_type(name):
    if name in MONEY:
        return "DECIMAL(18,2)"
    if name.startswith("review_comment"):
        return "TEXT"
    return "VARCHAR(128)"


def load_table(db, table, names):
    columns = names.split()
    definitions = ", ".join(f"{c} {field_type(c)}" for c in columns)
    db.execute(f"CREATE TABLE yugma_clean.{table} ({definitions})")
    placeholders = ",".join(["%s"] * len(columns))
    insert = f"INSERT INTO yugma_clean.{table} VALUES ({placeholders})"
    with db.cursor() as cur:
        for chunk in batched(source_rows(table, columns), 2000, strict=False):
            cur.executemany(insert, chunk)
    db.execute(corrupt_sql(table))
    for variant in ["clean", "corrupt"]:
        relation = f"yugma_{variant}.{table}"
        for col in columns:
            if col in ("order_id", "product_id", "customer_id", "seller_id"):
                db.execute(f"CREATE INDEX idx_{col} ON {relation} ({col})")
        count = db.execute(f"SELECT count(*) FROM {relation}").fetchone()[0]
        print(json.dumps({"variant": variant, "table": table, "rows": count}))


def main():
    with admin() as db:
        if db.execute("SELECT GET_LOCK('yugma.initialize', 60)").fetchone()[0] != 1:
            raise RuntimeError("Another initialization is in progress")
        if not os.getenv("MYSQL_ADMIN_USER"):
            setup_roles(db)
        db.execute("USE yugma_accounts")
        for statement in Path(__file__).with_name("accounts.sql").read_text().split(";"):
            if statement.strip():
                db.execute(statement)
        row = db.execute("SELECT sample FROM dataset_version").fetchone()
        if row:
            if bool(row[0]) != SAMPLE:
                raise ValueError("Use a different Compose project for sample data.")
            return
        for table, names in TABLES.items():
            load_table(db, table, names)
        db.execute("INSERT INTO dataset_version VALUES (%s)", (SAMPLE,))


if __name__ == "__main__":
    main()
