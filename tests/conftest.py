import threading

import pytest

import database.db as db_module


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    """
    Every test gets its own empty SQLite file instead of touching the real
    data/business_bot.db — this DB holds one real owner's live conversation
    history, so tests must never share or pollute it.
    """
    monkeypatch.setattr(db_module, "DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(db_module, "_local", threading.local())
    db_module._all_conns.clear()
    db_module.init_db()
    yield
    db_module.close_db()
