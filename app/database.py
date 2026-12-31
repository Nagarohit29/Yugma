"""One MySQL connection per transaction. Credentials never travel in URLs."""

import json
import os
from contextlib import contextmanager
from datetime import UTC, datetime
from uuid import UUID

import pymysql
from pymysql.constants import CLIENT
from pymysql.cursors import DictCursor


def parameters(values):
    if values is None:
        return None
    return tuple(str(v) if isinstance(v, UUID) else v for v in values)


class Database:
    def __init__(self, connection):
        self.connection = connection

    def cursor(self, *args):
        return self.connection.cursor(*args)

    def execute(self, statement, values=None):
        cursor = self.cursor()
        cursor.execute(statement, parameters(values))
        return cursor


class AccountCursor(DictCursor):
    def _conv_row(self, row):
        result = super()._conv_row(row)
        for key in ("example", "result"):
            if key in result:
                result[key] = json.loads(result[key])
        for key in ("flagged", "pinned", "show_code"):
            if key in result:
                result[key] = bool(result[key])
        if isinstance(result.get("created_at"), datetime):
            result["created_at"] = result["created_at"].replace(tzinfo=UTC)
        return result


@contextmanager
def connect(user, variable, schema=None, *, accounts=False):
    ca = os.getenv("MYSQL_CA")
    with pymysql.connect(
        ssl_ca=ca,
        ssl_verify_cert=bool(ca),
        host=os.getenv("MYSQL_HOST", "mysql"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=user,
        password=os.environ[variable],
        database=schema,
        charset="utf8mb4",
        connect_timeout=5,
        read_timeout=90,
        write_timeout=60,
        init_command="SET time_zone='+00:00'",
        client_flag=CLIENT.FOUND_ROWS,
        cursorclass=AccountCursor if accounts else pymysql.cursors.Cursor,
    ) as connection:
        try:
            yield Database(connection)
            connection.commit()
        except Exception:
            connection.rollback()
            raise


def database():
    return connect("yugma_app", "APP_PASSWORD", "yugma_accounts", accounts=True)


def admin():
    if os.getenv("MYSQL_ADMIN_USER"):
        return connect(os.environ["MYSQL_ADMIN_USER"], "MYSQL_LOADER_PASSWORD")
    return connect("root", "MYSQL_ROOT_PASSWORD")
