import pytest

import handlers.business_handler as business_handler
from config.settings import OWNER_ID
from database.conversations_repo import (
    get_conversation_history,
    get_message_count,
    save_message,
    upsert_conversation,
)
from database.settings_repo import get_connection, get_settings, set_setting, upsert_connection
from database.style_repo import get_contact_style, save_contact_style
from handlers.business_handler import _get_or_refresh_style, register_business_handlers
from tests._helpers import FailingBot, FakeBusinessConnection, FakeMessage

NOT_OWNER = OWNER_ID + 1
CONN = "conn-1"
CHAT = 100
CUSTOMER = 2


@pytest.fixture
def bot():
    from tests._helpers import FakeBot

    b = FakeBot()
    register_business_handlers(b)
    return b


def _connection_handler(bot):
    return bot.business_connection_handlers[0]


def _message_handler(bot):
    return bot.business_message_handlers[0]


def _always(monkeypatch, name, value):
    """Patch a handlers.business_handler-level import to a fixed value/callable."""
    monkeypatch.setattr(business_handler, name, value)


# --------------------------------------------------
# on_business_connection
# --------------------------------------------------


def test_connection_from_non_owner_is_ignored(bot):
    _connection_handler(bot)(FakeBusinessConnection("conn-x", user_id=NOT_OWNER))
    assert get_connection("conn-x") is None
    assert bot.sent == []


def test_connection_enabled_notifies_owner(bot):
    _connection_handler(bot)(FakeBusinessConnection(CONN, user_id=OWNER_ID, can_reply=True, is_enabled=True))
    row = get_connection(CONN)
    assert row["is_active"] == 1
    assert row["can_reply"] == 1
    assert "Ассистент подключён к твоему аккаунту" in bot.sent[-1][1]


def test_connection_disabled_notifies_owner(bot):
    _connection_handler(bot)(FakeBusinessConnection(CONN, user_id=OWNER_ID, is_enabled=False))
    row = get_connection(CONN)
    assert row["is_active"] == 0
    assert "Подключение ассистента отключено" in bot.sent[-1][1]


# --------------------------------------------------
# on_business_message — guard clauses
# --------------------------------------------------


def test_message_ignored_when_connection_missing(bot):
    handler = _message_handler(bot)
    handler(FakeMessage(text="hi", chat_id=CHAT, user_id=CUSTOMER, business_connection_id="no-such-conn"))
    assert bot.sent == []
    assert get_message_count("no-such-conn", CHAT) == 0


def test_message_ignored_when_connection_inactive(bot):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=False)
    handler = _message_handler(bot)
    handler(FakeMessage(text="hi", chat_id=CHAT, user_id=CUSTOMER, business_connection_id=CONN))
    assert bot.sent == []
    assert get_message_count(CONN, CHAT) == 0


def test_owner_reply_clears_pending_without_notification(bot):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    upsert_conversation(CONN, CHAT, CUSTOMER, "Anna", None, pending=True)

    handler = _message_handler(bot)
    handler(FakeMessage(text="On it!", chat_id=CHAT, user_id=OWNER_ID, business_connection_id=CONN))

    history = get_conversation_history(CONN, CHAT)
    assert history[-1]["role"] == "owner"
    assert history[-1]["text"] == "On it!"
    assert bot.sent == []  # no owner notification for the owner's own message


# --------------------------------------------------
# on_business_message — customer messages, no auto-reply
# --------------------------------------------------


def test_customer_message_within_hours_no_autoreply_notifies_pending(bot, monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")

    handler = _message_handler(bot)
    handler(FakeMessage(text="Do you have this?", chat_id=CHAT, user_id=CUSTOMER, business_connection_id=CONN))

    assert len(bot.sent) == 1
    chat_id, text, kwargs = bot.sent[0]
    assert chat_id == OWNER_ID
    assert "⏳ Ожидает ответа" in text
    assert "Запрос" in text


def test_customer_message_blocked_when_connection_cannot_reply(bot, monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=False, is_active=True)
    set_setting(OWNER_ID, "auto_reply", True)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")

    def boom(*a, **kw):
        raise AssertionError("generate_reply should never be called when can_reply is False")

    _always(monkeypatch, "generate_reply", boom)

    handler = _message_handler(bot)
    handler(FakeMessage(text="Do you have this?", chat_id=CHAT, user_id=CUSTOMER, business_connection_id=CONN))

    assert "⏳ Ожидает ответа" in bot.sent[-1][1]


def test_non_text_message_uses_placeholder_and_skips_classification(bot, monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    calls = []
    _always(monkeypatch, "classify_message", lambda text: calls.append(text) or "inquiry")

    handler = _message_handler(bot)
    handler(FakeMessage(text="", chat_id=CHAT, user_id=CUSTOMER, business_connection_id=CONN))

    assert calls == []  # classify_message never called for empty text
    assert "[нетекстовое сообщение]" in bot.sent[-1][1]
    assert "📨" in bot.sent[-1][1]  # "other" classification emoji


# --------------------------------------------------
# on_business_message — auto-reply paths
# --------------------------------------------------


def test_autoreply_on_generates_and_sends_reply(bot, monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    set_setting(OWNER_ID, "auto_reply", True)
    set_setting(OWNER_ID, "debounce_seconds", 0)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")
    _always(monkeypatch, "generate_reply", lambda *a, **kw: "Yes, we have it!")

    handler = _message_handler(bot)
    handler(FakeMessage(text="Do you have this?", chat_id=CHAT, user_id=CUSTOMER, business_connection_id=CONN))

    assert (CHAT, "Yes, we have it!", {"business_connection_id": CONN}) in bot.sent
    history = get_conversation_history(CONN, CHAT)
    assert history[-1]["role"] == "assistant"
    assert history[-1]["text"] == "Yes, we have it!"

    owner_notification = next(t for c, t, k in bot.sent if c == OWNER_ID)
    assert "✅ Авто-ответ отправлен" in owner_notification


def test_autoreply_fires_outside_business_hours_even_when_off(bot, monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    set_setting(OWNER_ID, "debounce_seconds", 0)
    # auto_reply setting stays False, but "outside business hours" should still trigger it
    _always(monkeypatch, "is_within_business_hours", lambda *a, **kw: False)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")
    _always(monkeypatch, "generate_reply", lambda *a, **kw: "We're closed, but here's an answer.")

    handler = _message_handler(bot)
    handler(FakeMessage(text="Are you open?", chat_id=CHAT, user_id=CUSTOMER, business_connection_id=CONN))

    assert any(c == CHAT for c, _, _ in bot.sent)


def test_autoreply_ai_failure_notifies_owner_and_keeps_pending(bot, monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    set_setting(OWNER_ID, "auto_reply", True)
    set_setting(OWNER_ID, "debounce_seconds", 0)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")
    _always(monkeypatch, "generate_reply", lambda *a, **kw: None)

    handler = _message_handler(bot)
    handler(FakeMessage(text="Do you have this?", chat_id=CHAT, user_id=CUSTOMER, business_connection_id=CONN))

    assert all(c != CHAT for c, _, _ in bot.sent)  # nothing sent to the customer
    owner_notification = next(t for c, t, k in bot.sent if c == OWNER_ID)
    assert "⚠️ AI недоступен" in owner_notification

    history = get_conversation_history(CONN, CHAT)
    assert all(r["role"] != "assistant" for r in history)


def test_autoreply_exception_is_treated_as_failure(bot, monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    set_setting(OWNER_ID, "auto_reply", True)
    set_setting(OWNER_ID, "debounce_seconds", 0)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")

    def boom(*a, **kw):
        raise RuntimeError("groq is down")

    _always(monkeypatch, "generate_reply", boom)

    handler = _message_handler(bot)
    handler(FakeMessage(text="Do you have this?", chat_id=CHAT, user_id=CUSTOMER, business_connection_id=CONN))

    owner_notification = next(t for c, t, k in bot.sent if c == OWNER_ID)
    assert "⚠️ AI недоступен" in owner_notification


def test_autoreply_send_failure_is_swallowed_and_reported_as_not_replied(monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    set_setting(OWNER_ID, "auto_reply", True)
    set_setting(OWNER_ID, "debounce_seconds", 0)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")
    _always(monkeypatch, "generate_reply", lambda *a, **kw: "Yes, we have it!")

    bot = FailingBot(raise_send_for=CHAT)  # sending to the customer chat blows up
    register_business_handlers(bot)
    _message_handler(bot)(FakeMessage(text="Do you have this?", chat_id=CHAT, user_id=CUSTOMER, business_connection_id=CONN))

    # No crash, no assistant message persisted, owner still gets notified
    history = get_conversation_history(CONN, CHAT)
    assert all(r["role"] != "assistant" for r in history)
    owner_notification = next(t for c, t, k in bot.sent if c == OWNER_ID)
    assert "⏳ Ожидает ответа" in owner_notification  # auto_replied stayed False


def test_owner_notification_failure_does_not_raise(monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")

    bot = FailingBot(raise_send_for=OWNER_ID)  # notifying the owner blows up
    register_business_handlers(bot)
    _message_handler(bot)(FakeMessage(text="Hi!", chat_id=CHAT, user_id=CUSTOMER, business_connection_id=CONN))

    assert bot.sent == []  # the failed send was never recorded, and nothing propagated


# --------------------------------------------------
# on_business_message — debounced auto-reply
# --------------------------------------------------


def test_autoreply_schedules_debounced_reply_by_default(bot, monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    set_setting(OWNER_ID, "auto_reply", True)  # debounce_seconds left at its default (45)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")

    scheduled = []
    _always(monkeypatch, "_schedule_debounce", lambda key, seconds, cb: scheduled.append((key, seconds, cb)))

    handler = _message_handler(bot)
    handler(FakeMessage(text="Do you have this?", chat_id=CHAT, user_id=CUSTOMER, business_connection_id=CONN))

    assert len(scheduled) == 1
    key, seconds, _ = scheduled[0]
    assert key == (CONN, CHAT)
    assert seconds == 45
    assert all(c != CHAT for c, _, _ in bot.sent)  # nothing sent to the customer yet

    owner_notification = next(t for c, t, k in bot.sent if c == OWNER_ID)
    assert "🕒 Авто-ответ через 45 сек" in owner_notification


def test_debounced_reply_fires_after_quiet_period(bot, monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    set_setting(OWNER_ID, "auto_reply", True)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")
    _always(monkeypatch, "generate_reply", lambda *a, **kw: "Yes, we have it!")
    # Fire the debounced callback immediately, as if the quiet period already elapsed
    _always(monkeypatch, "_schedule_debounce", lambda key, seconds, cb: cb())

    handler = _message_handler(bot)
    handler(FakeMessage(text="Do you have this?", chat_id=CHAT, user_id=CUSTOMER, business_connection_id=CONN))

    assert (CHAT, "Yes, we have it!", {"business_connection_id": CONN}) in bot.sent
    history = get_conversation_history(CONN, CHAT)
    assert history[-1]["role"] == "assistant"

    assert any("после паузы" in t for c, t, k in bot.sent if c == OWNER_ID)


def test_debounce_collapses_burst_into_one_reply(bot, monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    set_setting(OWNER_ID, "auto_reply", True)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")

    reply_calls = []

    def fake_generate_reply(text, history, *a, **kw):
        reply_calls.append(text)
        return "Got all three, here's one answer."

    _always(monkeypatch, "generate_reply", fake_generate_reply)

    scheduled = []
    _always(monkeypatch, "_schedule_debounce", lambda key, seconds, cb: scheduled.append(cb))

    handler = _message_handler(bot)
    handler(FakeMessage(text="msg one", chat_id=CHAT, user_id=CUSTOMER, business_connection_id=CONN))
    handler(FakeMessage(text="msg two", chat_id=CHAT, user_id=CUSTOMER, business_connection_id=CONN))
    handler(FakeMessage(text="msg three", chat_id=CHAT, user_id=CUSTOMER, business_connection_id=CONN))

    # Each message (re)scheduled the timer, but nothing fired yet
    assert len(scheduled) == 3
    assert all(c != CHAT for c, _, _ in bot.sent)

    # Only the last scheduled callback simulates the quiet period elapsing
    scheduled[-1]()

    customer_sends = [t for c, t, _ in bot.sent if c == CHAT]
    assert customer_sends == ["Got all three, here's one answer."]
    assert len(reply_calls) == 1  # one LLM call covering all three messages

    history = get_conversation_history(CONN, CHAT)
    user_texts = [r["text"] for r in history if r["role"] == "user"]
    assert user_texts == ["msg one", "msg two", "msg three"]


def test_owner_reply_cancels_pending_debounce(bot, monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    set_setting(OWNER_ID, "auto_reply", True)
    _always(monkeypatch, "classify_message", lambda text: "inquiry")
    _always(monkeypatch, "_schedule_debounce", lambda key, seconds, cb: None)

    cancelled = []
    _always(monkeypatch, "_cancel_debounce", lambda key: cancelled.append(key))

    handler = _message_handler(bot)
    handler(FakeMessage(text="Do you have this?", chat_id=CHAT, user_id=CUSTOMER, business_connection_id=CONN))
    handler(FakeMessage(text="On it!", chat_id=CHAT, user_id=OWNER_ID, business_connection_id=CONN))

    assert (CONN, CHAT) in cancelled


def test_send_debounced_reply_skips_if_owner_already_replied(bot):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    save_message(CONN, CHAT, "user", "hi")
    save_message(CONN, CHAT, "owner", "already handled it")

    business_handler._send_debounced_reply(bot, CONN, CHAT, OWNER_ID)

    assert bot.sent == []  # no debounced reply sent — owner beat it to it


def test_send_debounced_reply_notifies_on_ai_failure(bot, monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    save_message(CONN, CHAT, "user", "hi")
    _always(monkeypatch, "generate_reply", lambda *a, **kw: None)

    business_handler._send_debounced_reply(bot, CONN, CHAT, OWNER_ID)

    assert all(c != CHAT for c, _, _ in bot.sent)
    owner_notification = next(t for c, t, k in bot.sent if c == OWNER_ID)
    assert "⚠️ AI недоступен" in owner_notification


def test_send_debounced_reply_noop_when_connection_inactive(bot):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=False)
    save_message(CONN, CHAT, "user", "hi")

    business_handler._send_debounced_reply(bot, CONN, CHAT, OWNER_ID)

    assert bot.sent == []


# --------------------------------------------------
# edited / deleted business messages — logged only, never raise
# --------------------------------------------------


def test_edited_and_deleted_handlers_do_not_raise(bot):
    from tests._helpers import FakeDeletedMessages

    bot.edited_business_message_handlers[0](FakeMessage(text="edited", chat_id=CHAT, business_connection_id=CONN))
    bot.deleted_business_messages_handlers[0](FakeDeletedMessages([1, 2], CHAT, CONN))


# --------------------------------------------------
# _get_or_refresh_style
# --------------------------------------------------


def test_style_not_analyzed_below_threshold(monkeypatch):
    upsert_conversation(CONN, CHAT, CUSTOMER, "Anna", None, pending=True)  # message_count = 1

    calls = []
    _always(monkeypatch, "analyze_style", lambda history: calls.append(1) or "should not be used")

    assert _get_or_refresh_style(CONN, CHAT) is None
    assert calls == []


def test_style_analyzed_once_threshold_reached(monkeypatch):
    for _ in range(5):
        upsert_conversation(CONN, CHAT, CUSTOMER, "Anna", None, pending=True)
    save_message(CONN, CHAT, "user", "hi")
    save_message(CONN, CHAT, "owner", "hello")

    _always(monkeypatch, "analyze_style", lambda history: "When writing to this person, match this style: casual.")

    result = _get_or_refresh_style(CONN, CHAT)
    assert result == "When writing to this person, match this style: casual."
    assert get_contact_style(CHAT)["style_summary"] == result


def test_style_uses_cache_when_below_reanalysis_interval(monkeypatch):
    for _ in range(5):
        upsert_conversation(CONN, CHAT, CUSTOMER, "Anna", None, pending=True)
    save_contact_style(CHAT, CONN, "Cached style.", 5)

    calls = []
    _always(monkeypatch, "analyze_style", lambda history: calls.append(1) or "new style")

    assert _get_or_refresh_style(CONN, CHAT) == "Cached style."
    assert calls == []


def test_style_reanalyzes_after_interval(monkeypatch):
    for _ in range(25):
        upsert_conversation(CONN, CHAT, CUSTOMER, "Anna", None, pending=True)
    save_contact_style(CHAT, CONN, "Old style.", 5)

    _always(monkeypatch, "analyze_style", lambda history: "New style.")

    assert _get_or_refresh_style(CONN, CHAT) == "New style."
    assert get_contact_style(CHAT)["style_summary"] == "New style."


def test_style_falls_back_to_cache_when_reanalysis_fails(monkeypatch):
    for _ in range(25):
        upsert_conversation(CONN, CHAT, CUSTOMER, "Anna", None, pending=True)
    save_contact_style(CHAT, CONN, "Old style.", 5)

    _always(monkeypatch, "analyze_style", lambda history: None)

    assert _get_or_refresh_style(CONN, CHAT) == "Old style."
