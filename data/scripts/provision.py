"""Provision dedicated schemas. Only generated hexadecimal secrets enter DDL."""

import os
import re


def create_account(role, password, host):
    if not re.fullmatch("[a-fA-F0-9]{64}", password):
        raise ValueError("Use a generated 64-digit hexadecimal database password")
    suffix = " REQUIRE SSL" if host == "localhost" else ""
    return f"CREATE USER IF NOT EXISTS '{role}'@'{host}' IDENTIFIED BY '{password}'{suffix}"


def statements(*, local=False):
    for schema in ("yugma_accounts", "yugma_clean", "yugma_corrupt"):
        yield f"CREATE DATABASE IF NOT EXISTS {schema} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin"
    host = "localhost" if local else "%"
    yield create_account("yugma_readonly", os.environ["ANALYTICS_PASSWORD"], host)
    yield create_account("yugma_app", os.environ["APP_PASSWORD"], host)
    yield f"GRANT SELECT,INSERT,UPDATE,DELETE ON `yugma\\_accounts`.* TO 'yugma_app'@'{host}'"
    for schema in ("clean", "corrupt"):
        yield f"GRANT SELECT ON `yugma\\_{schema}`.* TO 'yugma_readonly'@'{host}'"
    if local:
        yield create_account("yugma_loader", os.environ["MYSQL_LOADER_PASSWORD"], host)
        for schema in ("accounts", "clean", "corrupt"):
            yield f"GRANT SELECT,INSERT,CREATE,INDEX,REFERENCES ON `yugma\\_{schema}`.* TO 'yugma_loader'@'{host}'"
