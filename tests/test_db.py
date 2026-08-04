import sqlite3

import database.db as db_module
from database.db import close_db, get_db


def test_get_db_returns_connection_with_row_factory():
    conn = get_db()
    assert isinstance(conn, sqlite3.Connection)
    assert conn.row_factory is sqlite3.Row


def test_get_db_returns_same_connection_across_calls():
    assert get_db() is get_db()


def test_wal_mode_enabled():
    mode = get_db().execute("PRAGMA journal_mode").fetchone()[0]
    assert mode.lower() == "wal"


def test_busy_timeout_configured():
    timeout = get_db().execute("PRAGMA busy_timeout").fetchone()[0]
    assert timeout == 5000


def test_all_tables_created():
    rows = get_db().execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    tables = {r["name"] for r in rows}
    expected = {
        "business_connections",
        "conversations",
        "messages",
        "templates",
        "contact_styles",
        "owner_settings",
    }
    assert expected.issubset(tables)


def test_close_db_allows_reconnect():
    conn_before = get_db()
    close_db()
    assert db_module._local.conn is None
    conn_after = get_db()
    assert conn_after is not conn_before
    # Schema should still be intact on the same file
    tables = conn_after.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    assert len(tables) > 0
