import sqlite3

import database.db as db_module
from database.db import close_db, get_db, init_db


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


def test_owner_settings_has_debounce_column_with_default():
    row = get_db().execute("PRAGMA table_info(owner_settings)").fetchall()
    columns = {r["name"]: r for r in row}
    assert "debounce_seconds" in columns
    assert columns["debounce_seconds"]["dflt_value"] == "45"


def test_migration_backfills_debounce_column_on_pre_existing_db():
    db = get_db()
    # Simulate a DB created before debounce_seconds existed
    db.execute("ALTER TABLE owner_settings RENAME TO owner_settings_old")
    db.execute("""
        CREATE TABLE owner_settings (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id            INTEGER UNIQUE NOT NULL,
            auto_reply          BOOLEAN DEFAULT 0,
            hours_start         TEXT    DEFAULT NULL,
            hours_end           TEXT    DEFAULT NULL,
            tz_offset_minutes   INTEGER DEFAULT 0,
            business_context    TEXT    DEFAULT NULL,
            updated_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    db.execute("INSERT INTO owner_settings (owner_id, auto_reply) VALUES (42, 1)")
    db.execute("DROP TABLE owner_settings_old")
    db.commit()

    init_db()

    row = get_db().execute(
        "SELECT debounce_seconds FROM owner_settings WHERE owner_id = 42"
    ).fetchone()
    assert row["debounce_seconds"] == 45


def test_close_db_allows_reconnect():
    conn_before = get_db()
    close_db()
    assert db_module._local.conn is None
    conn_after = get_db()
    assert conn_after is not conn_before
    # Schema should still be intact on the same file
    tables = conn_after.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    assert len(tables) > 0
