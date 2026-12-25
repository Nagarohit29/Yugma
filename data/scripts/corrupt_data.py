"""Use stable keys rather than RNG order so the experiment is reproducible."""

from app.catalog import TABLES


def corrupt_sql(table: str):
    if table not in TABLES:
        raise ValueError("Unknown table")
    fields = {name: name for name in TABLES[table].split()}
    if table == "orders":
        fields["order_purchase_timestamp"] = """CASE WHEN left(order_id,1)='a'
            THEN to_char(order_purchase_timestamp::timestamp,'DD/MM/YYYY HH24:MI:SS')
            ELSE order_purchase_timestamp END AS purchased_at"""
    if table == "order_items":
        fields["price"] = "CASE WHEN left(order_id,2)='01' THEN NULL ELSE price END AS price"
    select = ", ".join(fields.values())
    duplicates = (
        " UNION ALL SELECT * FROM source WHERE left(order_id,2)='02'" if table == "order_items" else ""
    )
    return f"CREATE TABLE corrupt.{table} AS WITH source AS (SELECT {select} FROM clean.{table}) SELECT * FROM source{duplicates}"
