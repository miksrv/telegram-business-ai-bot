from database.conversations_repo import (
    get_all_pending,
    get_conversation_history,
    get_message_count,
    get_today_stats,
    mark_not_pending,
    save_message,
    upsert_conversation,
)

CONN = "conn-1"


def test_upsert_conversation_creates_row_with_count_one():
    upsert_conversation(CONN, 111, 1, "Anna", "anna", pending=True)
    assert get_message_count(CONN, 111) == 1


def test_upsert_conversation_increments_count_on_repeat():
    upsert_conversation(CONN, 111, 1, "Anna", "anna", pending=True)
    upsert_conversation(CONN, 111, 1, "Anna", "anna", pending=True)
    upsert_conversation(CONN, 111, 1, "Anna", "anna", pending=True)
    assert get_message_count(CONN, 111) == 3


def test_upsert_conversation_updates_pending_flag():
    upsert_conversation(CONN, 111, 1, "Anna", "anna", pending=True)
    rows = get_all_pending()
    assert any(r["chat_id"] == 111 for r in rows)

    upsert_conversation(CONN, 111, 1, "Anna", "anna", pending=False)
    rows = get_all_pending()
    assert not any(r["chat_id"] == 111 for r in rows)


def test_mark_not_pending_clears_flag():
    upsert_conversation(CONN, 222, 1, "Bob", None, pending=True)
    mark_not_pending(CONN, 222)
    rows = get_all_pending()
    assert not any(r["chat_id"] == 222 for r in rows)


def test_mark_not_pending_on_missing_row_is_a_noop():
    mark_not_pending(CONN, 99999)  # should not raise


def test_get_all_pending_orders_by_last_message_desc():
    # CURRENT_TIMESTAMP only has 1-second resolution, so two upserts issued
    # back-to-back can land in the same second — set last_message_at directly
    # to make the ordering deterministic instead of racing the clock.
    from database.db import get_db

    upsert_conversation(CONN, 301, 1, "First", None, pending=True)
    upsert_conversation(CONN, 302, 1, "Second", None, pending=True)
    db = get_db()
    db.execute(
        "UPDATE conversations SET last_message_at = ? WHERE connection_id = ? AND chat_id = ?",
        ("2024-01-01 10:00:00", CONN, 301),
    )
    db.execute(
        "UPDATE conversations SET last_message_at = ? WHERE connection_id = ? AND chat_id = ?",
        ("2024-01-01 11:00:00", CONN, 302),
    )
    db.commit()

    rows = get_all_pending()
    chat_ids = [r["chat_id"] for r in rows]
    assert chat_ids.index(302) < chat_ids.index(301)


def test_get_all_pending_excludes_non_pending():
    upsert_conversation(CONN, 401, 1, "Pending", None, pending=True)
    upsert_conversation(CONN, 402, 1, "NotPending", None, pending=False)
    chat_ids = {r["chat_id"] for r in get_all_pending()}
    assert 401 in chat_ids
    assert 402 not in chat_ids


def test_save_message_and_get_conversation_history_order():
    save_message(CONN, 500, "user", "first")
    save_message(CONN, 500, "assistant", "second")
    save_message(CONN, 500, "user", "third")

    history = get_conversation_history(CONN, 500)
    texts = [r["text"] for r in history]
    assert texts == ["first", "second", "third"]


def test_get_conversation_history_respects_limit():
    for i in range(5):
        save_message(CONN, 501, "user", f"msg-{i}")

    history = get_conversation_history(CONN, 501, limit=2)
    texts = [r["text"] for r in history]
    assert texts == ["msg-3", "msg-4"]


def test_get_message_count_zero_for_unknown_conversation():
    assert get_message_count(CONN, 999999) == 0


def test_get_today_stats_counts_by_role():
    upsert_conversation(CONN, 600, 1, "Anna", None, pending=True)
    save_message(CONN, 600, "user", "question one")
    save_message(CONN, 600, "user", "question two")
    save_message(CONN, 600, "assistant", "reply one")

    stats = get_today_stats(CONN)
    assert stats["received"] >= 2
    assert stats["sent"] >= 1
    assert stats["pending"] >= 1


def test_get_today_stats_shape_for_empty_connection():
    stats = get_today_stats("connection-with-no-data")
    assert stats == {"received": 0, "sent": 0, "pending": 0}
