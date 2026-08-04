import logging
import os
import sqlite3
import threading

from config.settings import DB_PATH

_local = threading.local()
_all_conns: list[sqlite3.Connection] = []
_all_conns_lock = threading.Lock()


def get_db() -> sqlite3.Connection:
    # Bot handlers run in multiple threads (see telebot threaded=True). A single
    # sqlite3.Connection shared across threads — even with check_same_thread=False —
    # can raise "bad parameter or other API misuse" under concurrent access, so each
    # thread gets its own connection instead; WAL + a busy timeout let them all read/write
    # the same file concurrently without "database is locked" errors.
    conn = getattr(_local, "conn", None)
    if conn is None:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        _local.conn = conn
        with _all_conns_lock:
            _all_conns.append(conn)
    return conn


def init_db() -> None:
    db = get_db()
    db.executescript("""
        CREATE TABLE IF NOT EXISTS business_connections (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            connection_id   TEXT    UNIQUE NOT NULL,
            owner_id        INTEGER NOT NULL,
            can_reply       BOOLEAN DEFAULT 1,
            is_active       BOOLEAN DEFAULT 1,
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS conversations (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            connection_id   TEXT    NOT NULL,
            chat_id         INTEGER NOT NULL,
            user_id         INTEGER,
            user_name       TEXT,
            username        TEXT,
            last_message_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            -- counts only customer-sent messages (incremented in upsert_conversation),
            -- not owner/assistant replies — used as the style-analysis trigger threshold
            message_count   INTEGER DEFAULT 0,
            is_pending      BOOLEAN DEFAULT 0,
            UNIQUE(connection_id, chat_id)
        );

        CREATE TABLE IF NOT EXISTS messages (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            connection_id   TEXT    NOT NULL,
            chat_id         INTEGER NOT NULL,
            role            TEXT    NOT NULL,
            text            TEXT    NOT NULL,
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE INDEX IF NOT EXISTS idx_messages_chat
            ON messages(connection_id, chat_id, created_at);

        CREATE TABLE IF NOT EXISTS templates (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id    INTEGER NOT NULL,
            name        TEXT    NOT NULL,
            text        TEXT    NOT NULL,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(owner_id, name)
        );

        CREATE TABLE IF NOT EXISTS contact_styles (
            chat_id         INTEGER PRIMARY KEY,
            connection_id   TEXT    NOT NULL,
            style_summary   TEXT    NOT NULL,
            msg_count       INTEGER DEFAULT 0,
            analyzed_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS owner_settings (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id            INTEGER UNIQUE NOT NULL,
            auto_reply          BOOLEAN DEFAULT 0,
            hours_start         TEXT    DEFAULT NULL,
            hours_end           TEXT    DEFAULT NULL,
            tz_offset_minutes   INTEGER DEFAULT 0,
            business_context    TEXT    DEFAULT NULL,
            debounce_seconds    INTEGER DEFAULT 45,
            updated_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)

    # Migrate DBs created before debounce_seconds existed — SQLite backfills
    # existing rows with the column's DEFAULT when added this way.
    columns = {row["name"] for row in db.execute("PRAGMA table_info(owner_settings)").fetchall()}
    if "debounce_seconds" not in columns:
        db.execute("ALTER TABLE owner_settings ADD COLUMN debounce_seconds INTEGER DEFAULT 45")

    db.commit()
    logging.info("Database initialized: %s", DB_PATH)


def close_db() -> None:
    with _all_conns_lock:
        for conn in _all_conns:
            conn.close()
        _all_conns.clear()
    _local.conn = None
