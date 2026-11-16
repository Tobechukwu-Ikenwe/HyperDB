"""Read-only SQLite file connection helpers for the natural-language demo."""

from contextlib import closing
from pathlib import Path
import sqlite3
import time


RESULT_ROW_LIMIT = 100
QUERY_TIMEOUT_SECONDS = 10


def open_read_only(path: str | Path) -> sqlite3.Connection:
    """Open an existing SQLite database without permitting database writes."""
    database_path = Path(path).expanduser().resolve(strict=True)
    if not database_path.is_file():
        raise ValueError(f"Database path is not a file: {database_path}")

    connection = sqlite3.connect(database_path.as_uri() + "?mode=ro", uri=True)
    connection.execute("PRAGMA query_only = ON")
    return connection


def database_schema(path: str | Path) -> str:
    """Return table and column names from an existing SQLite file."""
    with closing(open_read_only(path)) as connection:
        tables = connection.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name"
        ).fetchall()
        definitions = []
        for (name,) in tables:
            quoted_name = name.replace('"', '""')
            columns = connection.execute(
                f'PRAGMA table_info("{quoted_name}")'
            ).fetchall()
            fields = [column[1] for column in columns]
            definitions.append(f"{name} ({', '.join(fields)})")
    if not definitions:
        raise ValueError("The SQLite database contains no user tables or views")
    return "\n".join(definitions)


def _read_only_authorizer(
    action: int,
    _arg1: str | None,
    _arg2: str | None,
    _database: str | None,
    _source: str | None,
) -> int:
    allowed = {
        sqlite3.SQLITE_SELECT,
        sqlite3.SQLITE_READ,
        sqlite3.SQLITE_FUNCTION,
    }
    recursive = getattr(sqlite3, "SQLITE_RECURSIVE", None)
    if recursive is not None:
        allowed.add(recursive)
    return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY


def execute_read_only(path: str | Path, sql: str) -> dict:
    """Execute one read-only query, returning at most RESULT_ROW_LIMIT rows."""
    deadline = time.monotonic() + QUERY_TIMEOUT_SECONDS
    with closing(open_read_only(path)) as connection:
        connection.set_authorizer(_read_only_authorizer)
        connection.set_progress_handler(
            lambda: int(time.monotonic() >= deadline), 10_000
        )
        cursor = connection.execute(sql)
        if cursor.description is None:
            raise ValueError("The generated SQL did not return rows")
        columns = [column[0] for column in cursor.description]
        rows = cursor.fetchmany(RESULT_ROW_LIMIT + 1)
        return {
            "columns": columns,
            "rows": [list(row) for row in rows[:RESULT_ROW_LIMIT]],
            "truncated": len(rows) > RESULT_ROW_LIMIT,
        }
