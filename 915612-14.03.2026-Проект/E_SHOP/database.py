from __future__ import annotations

import logging
import os
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterator

BASE_DIR = Path(__file__).resolve().parent
VENDOR_DIR = BASE_DIR / ".deps"
if VENDOR_DIR.exists():
    sys.path.insert(0, str(VENDOR_DIR))

import mysql.connector
import sqlparse
from dotenv import load_dotenv

PROJECT_DIR = BASE_DIR.parent
SQL_DIR = PROJECT_DIR / "БД"


def resolve_sql_dir() -> Path:
    preferred = PROJECT_DIR / "БД"
    if preferred.exists():
        return preferred

    for candidate in PROJECT_DIR.iterdir():
        if not candidate.is_dir():
            continue
        if (candidate / "TABLE.sql").exists() and (candidate / "INSERT.sql").exists():
            return candidate

    raise FileNotFoundError("Не найдена папка с SQL-скриптами TABLE.sql и INSERT.sql.")


SQL_DIR = resolve_sql_dir()

load_dotenv(BASE_DIR / ".env")

LOGGER = logging.getLogger(__name__)

EXPECTED_SCHEMA = {
    "Categories": {"id", "name"},
    "Products": {
        "id",
        "name",
        "description",
        "price",
        "quantity",
        "image_url",
        "category_id",
        "manufacturer",
        "brand",
        "energy_consumption",
        "color",
        "warranty",
    },
    "Users": {"id", "username", "hash", "salt", "role", "phone", "email", "avatar_url"},
    "UserAddresses": {"id", "user_id", "address"},
    "UserCart": {"id", "user_id", "product_id", "quantity"},
    "Orders": {"id", "user_id", "order_date", "status", "total_price", "delivery_address"},
    "OrderDetails": {"id", "order_id", "product_id", "quantity", "price_per_item"},
}


@dataclass(frozen=True)
class Settings:
    host: str = os.getenv("ESHOP_DB_HOST", "localhost")
    port: int = int(os.getenv("ESHOP_DB_PORT", "3306"))
    database: str = os.getenv("ESHOP_DB_NAME", "e_shop")

    bootstrap_user: str = os.getenv("ESHOP_DB_BOOTSTRAP_USER", "root")
    bootstrap_password: str = os.getenv("ESHOP_DB_BOOTSTRAP_PASSWORD", "")

    guest_user: str = os.getenv("ESHOP_DB_GUEST_USER", "guest_user")
    guest_password: str = os.getenv("ESHOP_DB_GUEST_PASSWORD", "guest")

    app_user: str = os.getenv("ESHOP_DB_APP_USER", "app_user")
    app_password: str = os.getenv("ESHOP_DB_APP_PASSWORD", "user")

    admin_user: str = os.getenv("ESHOP_DB_ADMIN_USER", "admin_user")
    admin_password: str = os.getenv("ESHOP_DB_ADMIN_PASSWORD", "admin")

    secret_key: str = os.getenv("ESHOP_SECRET_KEY", "change-me-please")
    debug: bool = os.getenv("ESHOP_DEBUG", "false").lower() == "true"
    host_bind: str = os.getenv("ESHOP_HOST", "127.0.0.1")
    port_bind: int = int(os.getenv("ESHOP_PORT", "8000"))


SETTINGS = Settings()


def _escape_sql(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "''")


def _connection_kwargs(user: str, password: str, include_database: bool = True) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "host": SETTINGS.host,
        "port": SETTINGS.port,
        "user": user,
        "password": password,
        "charset": "utf8mb4",
        "use_unicode": True,
        "autocommit": False,
    }
    if include_database:
        kwargs["database"] = SETTINGS.database
    return kwargs


def create_connection(user: str, password: str, include_database: bool = True) -> mysql.connector.MySQLConnection:
    return mysql.connector.connect(**_connection_kwargs(user, password, include_database=include_database))


def credentials_for_role(role: str) -> tuple[str, str]:
    if role == "admin":
        return SETTINGS.admin_user, SETTINGS.admin_password
    if role == "guest":
        return SETTINGS.guest_user, SETTINGS.guest_password
    return SETTINGS.app_user, SETTINGS.app_password


@contextmanager
def role_connection(role: str = "user", include_database: bool = True) -> Iterator[mysql.connector.MySQLConnection]:
    user, password = credentials_for_role(role)
    connection = create_connection(user, password, include_database=include_database)
    try:
        yield connection
    finally:
        connection.close()


@contextmanager
def bootstrap_connection(include_database: bool = False) -> Iterator[mysql.connector.MySQLConnection]:
    connection = create_connection(
        SETTINGS.bootstrap_user,
        SETTINGS.bootstrap_password,
        include_database=include_database,
    )
    try:
        yield connection
    finally:
        connection.close()


def serialize_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def serialize_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {key: serialize_value(value) for key, value in row.items()}


def serialize_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [serialize_row(row) for row in rows]


def database_exists(connection: mysql.connector.MySQLConnection) -> bool:
    cursor = connection.cursor()
    try:
        cursor.execute("SHOW DATABASES LIKE %s", (SETTINGS.database,))
        return cursor.fetchone() is not None
    finally:
        cursor.close()


def schema_is_valid(connection: mysql.connector.MySQLConnection) -> bool:
    cursor = connection.cursor()
    try:
        cursor.execute(
            """
            SELECT table_name, column_name
            FROM information_schema.columns
            WHERE table_schema = %s
            """,
            (SETTINGS.database,),
        )
        rows = cursor.fetchall()
    finally:
        cursor.close()

    if not rows:
        return False

    actual: dict[str, set[str]] = {}
    for table_name, column_name in rows:
        normalized_table = str(table_name).lower()
        normalized_column = str(column_name).lower()
        actual.setdefault(normalized_table, set()).add(normalized_column)

    for table_name, expected_columns in EXPECTED_SCHEMA.items():
        normalized_table = table_name.lower()
        normalized_expected = {column.lower() for column in expected_columns}
        if normalized_table not in actual:
            LOGGER.warning("Таблица %s отсутствует.", table_name)
            return False
        if not normalized_expected.issubset(actual[normalized_table]):
            LOGGER.warning("У таблицы %s не хватает колонок.", table_name)
            return False
    return True


def run_sql_script(connection: mysql.connector.MySQLConnection, script_path: Path) -> None:
    content = script_path.read_text(encoding="utf-8")
    statements = [statement.strip() for statement in sqlparse.split(content) if statement.strip()]
    cursor = connection.cursor()
    try:
        for statement in statements:
            cursor.execute(statement)
        connection.commit()
    finally:
        cursor.close()


def recreate_database() -> None:
    LOGGER.warning("Запускаю переинициализацию базы %s.", SETTINGS.database)
    with bootstrap_connection(include_database=False) as connection:
        cursor = connection.cursor()
        try:
            cursor.execute(f"DROP DATABASE IF EXISTS `{SETTINGS.database}`")
            cursor.execute(
                f"CREATE DATABASE `{SETTINGS.database}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
            connection.commit()
        finally:
            cursor.close()

    with bootstrap_connection(include_database=True) as seeded_connection:
        run_sql_script(seeded_connection, SQL_DIR / "TABLE.sql")
        run_sql_script(seeded_connection, SQL_DIR / "INSERT.sql")


def _create_roles(cursor: mysql.connector.cursor.MySQLCursor) -> None:
    cursor.execute("CREATE ROLE IF NOT EXISTS `eshop_guest_role`")
    cursor.execute("CREATE ROLE IF NOT EXISTS `eshop_app_role`")
    cursor.execute("CREATE ROLE IF NOT EXISTS `eshop_admin_role`")

    cursor.execute(f"GRANT SELECT ON `{SETTINGS.database}`.* TO `eshop_guest_role`")
    cursor.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON `{SETTINGS.database}`.* TO `eshop_app_role`")
    cursor.execute(f"GRANT ALL PRIVILEGES ON `{SETTINGS.database}`.* TO `eshop_admin_role`")


def _ensure_users(cursor: mysql.connector.cursor.MySQLCursor) -> None:
    principals = [
        (SETTINGS.guest_user, SETTINGS.guest_password, "eshop_guest_role"),
        (SETTINGS.app_user, SETTINGS.app_password, "eshop_app_role"),
        (SETTINGS.admin_user, SETTINGS.admin_password, "eshop_admin_role"),
    ]
    hosts = ["localhost", "%"]

    for username, password, role_name in principals:
        username_sql = _escape_sql(username)
        password_sql = _escape_sql(password)
        for host in hosts:
            host_sql = _escape_sql(host)
            cursor.execute(
                f"CREATE USER IF NOT EXISTS '{username_sql}'@'{host_sql}' IDENTIFIED BY '{password_sql}'"
            )
            cursor.execute(f"ALTER USER '{username_sql}'@'{host_sql}' IDENTIFIED BY '{password_sql}'")
            cursor.execute(f"GRANT `{role_name}` TO '{username_sql}'@'{host_sql}'")
            cursor.execute(f"SET DEFAULT ROLE `{role_name}` TO '{username_sql}'@'{host_sql}'")


def _grant_users_without_roles(cursor: mysql.connector.cursor.MySQLCursor) -> None:
    principals = [
        (SETTINGS.guest_user, SETTINGS.guest_password, "SELECT"),
        (SETTINGS.app_user, SETTINGS.app_password, "SELECT, INSERT, UPDATE, DELETE"),
        (SETTINGS.admin_user, SETTINGS.admin_password, "ALL PRIVILEGES"),
    ]
    hosts = ["localhost", "%"]

    for username, password, grants in principals:
        username_sql = _escape_sql(username)
        password_sql = _escape_sql(password)
        for host in hosts:
            host_sql = _escape_sql(host)
            cursor.execute(
                f"CREATE USER IF NOT EXISTS '{username_sql}'@'{host_sql}' IDENTIFIED BY '{password_sql}'"
            )
            cursor.execute(f"ALTER USER '{username_sql}'@'{host_sql}' IDENTIFIED BY '{password_sql}'")
            cursor.execute(f"GRANT {grants} ON `{SETTINGS.database}`.* TO '{username_sql}'@'{host_sql}'")


def ensure_security_principals() -> None:
    with bootstrap_connection(include_database=False) as connection:
        cursor = connection.cursor()
        try:
            try:
                _create_roles(cursor)
                _ensure_users(cursor)
            except mysql.connector.Error:
                LOGGER.exception("Не удалось создать роли MySQL, переключаюсь на прямые GRANT.")
                _grant_users_without_roles(cursor)
            cursor.execute("FLUSH PRIVILEGES")
            connection.commit()
        finally:
            cursor.close()


def ensure_database_initialized() -> None:
    with bootstrap_connection(include_database=False) as connection:
        db_exists = database_exists(connection)

    if not db_exists:
        recreate_database()
    else:
        with bootstrap_connection(include_database=True) as connection:
            if not schema_is_valid(connection):
                recreate_database()

    ensure_security_principals()
