import pytest

import handlers.callback_handler as callback_handler
from config.settings import OWNER_ID
from database.conversations_repo import get_conversation_history, save_message, upsert_conversation
from database.settings_repo import upsert_connection
from database.templates_repo import upsert_template
from handlers.callback_handler import register_callback_handlers
from tests._helpers import FailingBot, FakeBot, FakeCallback

NOT_OWNER = OWNER_ID + 1
CONN = "conn-1"
CHAT = 100


@pytest.fixture
def bot():
    b = FakeBot()
    register_callback_handlers(b)
    return b


# --------------------------------------------------
# owner-only enforcement (shared across all three callbacks)
# --------------------------------------------------


@pytest.mark.parametrize("data", ["tpl_list:100:conn-1", "tpl_send:1:100:conn-1", "ar_now:100:conn-1"])
def test_non_owner_is_ignored(bot, data):
    call = FakeCallback(data, user_id=NOT_OWNER)
    bot.dispatch_callback(call)
    assert bot.sent == []
    assert bot.answered == [(call.id, None)]


# --------------------------------------------------
# tpl_list
# --------------------------------------------------


def test_tpl_list_no_templates(bot):
    call = FakeCallback(f"tpl_list:{CHAT}:{CONN}", user_id=OWNER_ID)
    bot.dispatch_callback(call)
    assert "Шаблонов нет" in bot.answered[-1][1]


def test_tpl_list_shows_picker(bot):
    upsert_template(OWNER_ID, "hello", "Hi there!")
    call = FakeCallback(f"tpl_list:{CHAT}:{CONN}", user_id=OWNER_ID)
    bot.dispatch_callback(call)
    assert len(bot.edited_markup) == 1
    assert bot.answered[-1] == (call.id, None)


def test_tpl_list_swallows_edit_failure(monkeypatch):
    upsert_template(OWNER_ID, "hello", "Hi there!")
    failing_bot = FailingBot(raise_edit=True)
    register_callback_handlers(failing_bot)
    call = FakeCallback(f"tpl_list:{CHAT}:{CONN}", user_id=OWNER_ID)
    failing_bot.dispatch_callback(call)
    assert failing_bot.answered[-1] == (call.id, None)  # still answers despite the edit failure


# --------------------------------------------------
# tpl_send
# --------------------------------------------------


def test_tpl_send_template_not_found(bot):
    call = FakeCallback(f"tpl_send:999:{CHAT}:{CONN}", user_id=OWNER_ID)
    bot.dispatch_callback(call)
    assert "Шаблон не найден" in bot.answered[-1][1]
    assert bot.sent == []


def _template_id(owner=OWNER_ID, name="hello", text="Hi there!"):
    from database.templates_repo import list_templates

    upsert_template(owner, name, text)
    return next(t["id"] for t in list_templates(owner) if t["name"] == name)


def test_tpl_send_blocked_when_connection_inactive(bot):
    tid = _template_id()
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=False)
    call = FakeCallback(f"tpl_send:{tid}:{CHAT}:{CONN}", user_id=OWNER_ID)
    bot.dispatch_callback(call)
    assert "Нет активного подключения" in bot.answered[-1][1]
    assert bot.sent == []


def test_tpl_send_blocked_when_cannot_reply(bot):
    tid = _template_id()
    upsert_connection(CONN, OWNER_ID, can_reply=False, is_active=True)
    call = FakeCallback(f"tpl_send:{tid}:{CHAT}:{CONN}", user_id=OWNER_ID)
    bot.dispatch_callback(call)
    assert "Нет активного подключения" in bot.answered[-1][1]
    assert bot.sent == []


def test_tpl_send_success(bot):
    tid = _template_id(name="hello", text="Hi there!")
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    call = FakeCallback(f"tpl_send:{tid}:{CHAT}:{CONN}", user_id=OWNER_ID)
    bot.dispatch_callback(call)

    assert bot.sent == [(CHAT, "Hi there!", {"business_connection_id": CONN})]
    assert "отправлен" in bot.answered[-1][1]
    history = get_conversation_history(CONN, CHAT)
    assert history[-1]["role"] == "assistant"
    assert history[-1]["text"] == "Hi there!"
    assert len(bot.edited_markup) == 1


def test_tpl_send_cancels_pending_debounce(bot, monkeypatch):
    tid = _template_id(name="hello", text="Hi there!")
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)

    cancelled = []
    monkeypatch.setattr(callback_handler, "_cancel_debounce", lambda key: cancelled.append(key))

    call = FakeCallback(f"tpl_send:{tid}:{CHAT}:{CONN}", user_id=OWNER_ID)
    bot.dispatch_callback(call)

    assert (CONN, CHAT) in cancelled


def test_tpl_send_reports_error_when_send_fails():
    tid = _template_id(name="hello", text="Hi there!")
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)

    failing_bot = FailingBot(raise_send_for=CHAT)
    register_callback_handlers(failing_bot)
    call = FakeCallback(f"tpl_send:{tid}:{CHAT}:{CONN}", user_id=OWNER_ID)
    failing_bot.dispatch_callback(call)

    assert "Ошибка при отправке" in failing_bot.answered[-1][1]
    history = get_conversation_history(CONN, CHAT)
    assert all(r["role"] != "assistant" for r in history)


# --------------------------------------------------
# ar_now
# --------------------------------------------------


def test_ar_now_blocked_when_connection_inactive(bot):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=False)
    call = FakeCallback(f"ar_now:{CHAT}:{CONN}", user_id=OWNER_ID)
    bot.dispatch_callback(call)
    assert "Нет активного подключения" in bot.answered[-1][1]


def test_ar_now_no_customer_messages(bot):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    call = FakeCallback(f"ar_now:{CHAT}:{CONN}", user_id=OWNER_ID)
    bot.dispatch_callback(call)
    assert "Нет сообщений для ответа" in bot.answered[-1][1]


def test_ar_now_success(bot, monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    upsert_conversation(CONN, CHAT, 1, "Anna", None, pending=True)
    save_message(CONN, CHAT, "user", "Do you have this in stock?")

    monkeypatch.setattr(callback_handler, "generate_reply", lambda *a, **kw: "Yes, it's in stock!")

    call = FakeCallback(f"ar_now:{CHAT}:{CONN}", user_id=OWNER_ID)
    bot.dispatch_callback(call)

    assert (CHAT, "Yes, it's in stock!", {"business_connection_id": CONN}) in bot.sent
    history = get_conversation_history(CONN, CHAT)
    assert history[-1]["role"] == "assistant"
    assert any("Авто-ответ отправлен" in text for _, text, _ in bot.sent)


def test_ar_now_cancels_pending_debounce(bot, monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    upsert_conversation(CONN, CHAT, 1, "Anna", None, pending=True)
    save_message(CONN, CHAT, "user", "Do you have this in stock?")
    monkeypatch.setattr(callback_handler, "generate_reply", lambda *a, **kw: "Yes, it's in stock!")

    cancelled = []
    monkeypatch.setattr(callback_handler, "_cancel_debounce", lambda key: cancelled.append(key))

    call = FakeCallback(f"ar_now:{CHAT}:{CONN}", user_id=OWNER_ID)
    bot.dispatch_callback(call)

    assert (CONN, CHAT) in cancelled


def test_ar_now_generation_failure(bot, monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    upsert_conversation(CONN, CHAT, 1, "Anna", None, pending=True)
    save_message(CONN, CHAT, "user", "Do you have this in stock?")

    monkeypatch.setattr(callback_handler, "generate_reply", lambda *a, **kw: None)

    call = FakeCallback(f"ar_now:{CHAT}:{CONN}", user_id=OWNER_ID)
    bot.dispatch_callback(call)

    assert any("Не удалось сгенерировать ответ" in text for _, text, _ in bot.sent)
    history = get_conversation_history(CONN, CHAT)
    assert all(r["role"] != "assistant" for r in history)


def test_ar_now_reports_error_when_send_fails(monkeypatch):
    upsert_connection(CONN, OWNER_ID, can_reply=True, is_active=True)
    upsert_conversation(CONN, CHAT, 1, "Anna", None, pending=True)
    save_message(CONN, CHAT, "user", "Do you have this in stock?")
    monkeypatch.setattr(callback_handler, "generate_reply", lambda *a, **kw: "Yes, it's in stock!")

    # FakeCallback's message.chat.id defaults to 1, distinct from CHAT (100), so
    # the failure is isolated to the customer send and the error report succeeds.
    failing_bot = FailingBot(raise_send_for=CHAT)
    register_callback_handlers(failing_bot)
    call = FakeCallback(f"ar_now:{CHAT}:{CONN}", user_id=OWNER_ID)
    failing_bot.dispatch_callback(call)

    assert any("Ошибка отправки" in text for _, text, _ in failing_bot.sent)
    history = get_conversation_history(CONN, CHAT)
    assert all(r["role"] != "assistant" for r in history)


# --------------------------------------------------
# cancel
# --------------------------------------------------


def test_cancel_clears_markup_and_answers(bot):
    call = FakeCallback("cancel", user_id=OWNER_ID)
    bot.dispatch_callback(call)
    assert len(bot.edited_markup) == 1
    assert bot.answered[-1][1] == "Отменено"


def test_cancel_swallows_edit_failure():
    failing_bot = FailingBot(raise_edit=True)
    register_callback_handlers(failing_bot)
    call = FakeCallback("cancel", user_id=OWNER_ID)
    failing_bot.dispatch_callback(call)
    assert failing_bot.answered[-1][1] == "Отменено"
