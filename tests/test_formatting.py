from tests._helpers import FakeUser
from utils.formatting import (
    build_notification_keyboard,
    format_notification,
    format_status,
    format_user_name,
)

# --------------------------------------------------
# format_user_name
# --------------------------------------------------


def test_format_user_name_first_and_last():
    assert format_user_name(FakeUser(first_name="John", last_name="Doe")) == "John Doe"


def test_format_user_name_first_only():
    assert format_user_name(FakeUser(first_name="John", last_name=None)) == "John"


def test_format_user_name_missing_falls_back():
    assert format_user_name(FakeUser(first_name="", last_name=None)) == "Неизвестный"


# --------------------------------------------------
# format_notification
# --------------------------------------------------


def test_format_notification_known_classification():
    user = FakeUser(first_name="Anna", username="anna_doe")
    text = format_notification(user, "Do you have this in stock?", "inquiry", auto_replied=False)
    assert "💬" in text
    assert "Запрос" in text
    assert "Anna" in text
    assert "@anna_doe" in text
    assert "Do you have this in stock?" in text
    assert "⏳ Ожидает ответа" in text


def test_format_notification_unknown_classification_falls_back():
    user = FakeUser(first_name="Anna")
    text = format_notification(user, "hi", "not-a-real-category", auto_replied=False)
    assert "📨" in text
    assert "Сообщение" in text


def test_format_notification_escapes_html():
    user = FakeUser(first_name="<b>Anna</b>", username="anna")
    text = format_notification(user, "<script>alert(1)</script>", "other", auto_replied=False)
    assert "<script>" not in text
    assert "&lt;script&gt;" in text


def test_format_notification_truncates_long_text():
    long_text = "a" * 400
    user = FakeUser(first_name="Anna")
    text = format_notification(user, long_text, "other", auto_replied=False)
    assert "a" * 300 + "..." in text
    assert "a" * 301 not in text


def test_format_notification_status_variants():
    user = FakeUser(first_name="Anna")
    assert "✅ Авто-ответ отправлен" in format_notification(user, "hi", "other", auto_replied=True)
    assert "⚠️ AI недоступен" in format_notification(user, "hi", "other", auto_replied=False, ai_failed=True)
    assert "⏳ Ожидает ответа" in format_notification(user, "hi", "other", auto_replied=False)


def test_format_notification_debounce_scheduled_status():
    user = FakeUser(first_name="Anna")
    text = format_notification(user, "hi", "other", auto_replied=False, debounce_seconds=45)
    assert "🕒 Авто-ответ через 45 сек" in text


def test_format_notification_ai_failed_takes_priority_over_debounce():
    user = FakeUser(first_name="Anna")
    text = format_notification(
        user, "hi", "other", auto_replied=False, ai_failed=True, debounce_seconds=45
    )
    assert "⚠️ AI недоступен" in text
    assert "🕒" not in text


# --------------------------------------------------
# build_notification_keyboard
# --------------------------------------------------


def _flatten_buttons(kb):
    return [btn for row in kb.keyboard for btn in row]


def test_keyboard_has_both_buttons_when_not_replied_and_templates_exist():
    kb = build_notification_keyboard(1, "conn1", auto_replied=False, has_templates=True)
    callback_data = {btn.callback_data for btn in _flatten_buttons(kb)}
    assert "tpl_list:1:conn1" in callback_data
    assert "ar_now:1:conn1" in callback_data


def test_keyboard_omits_autoreply_button_when_already_replied():
    kb = build_notification_keyboard(1, "conn1", auto_replied=True, has_templates=True)
    callback_data = {btn.callback_data for btn in _flatten_buttons(kb)}
    assert "ar_now:1:conn1" not in callback_data
    assert "tpl_list:1:conn1" in callback_data


def test_keyboard_omits_template_button_when_no_templates():
    kb = build_notification_keyboard(1, "conn1", auto_replied=False, has_templates=False)
    callback_data = {btn.callback_data for btn in _flatten_buttons(kb)}
    assert "tpl_list:1:conn1" not in callback_data
    assert "ar_now:1:conn1" in callback_data


def test_keyboard_is_none_when_nothing_to_show():
    kb = build_notification_keyboard(1, "conn1", auto_replied=True, has_templates=False)
    assert kb is None


# --------------------------------------------------
# format_status
# --------------------------------------------------

_DEFAULT_SETTINGS = {
    "auto_reply": False,
    "hours_start": None,
    "hours_end": None,
    "tz_offset_minutes": 0,
    "business_context": None,
}


def test_format_status_no_connection():
    text = format_status(None, _DEFAULT_SETTINGS, {"received": 0, "sent": 0, "pending": 0})
    assert "❌ Нет подключения" in text
    assert "🤖 <b>Статус ассистента</b>" in text


def test_format_status_active_connection_can_reply():
    connection = {"is_active": 1, "can_reply": 1}
    text = format_status(connection, _DEFAULT_SETTINGS, {"received": 3, "sent": 1, "pending": 1})
    assert "✅ Активно" in text
    assert "🟢 может отвечать" in text
    assert "Получено сообщений: 3" in text


def test_format_status_active_connection_read_only():
    connection = {"is_active": 1, "can_reply": 0}
    text = format_status(connection, _DEFAULT_SETTINGS, {})
    assert "🔴 только чтение" in text


def test_format_status_auto_reply_and_hours():
    settings = {**_DEFAULT_SETTINGS, "auto_reply": True, "hours_start": "09:00", "hours_end": "18:00", "tz_offset_minutes": 180}
    text = format_status(None, settings, {})
    assert "🟢 Включён" in text
    assert "09:00 – 18:00 (UTC+3)" in text


def test_format_status_context_set():
    settings = {**_DEFAULT_SETTINGS, "business_context": "I run a photo studio"}
    text = format_status(None, settings, {})
    assert "Личный контекст: ✅ Задан" in text


def test_format_status_debounce_default_when_missing():
    text = format_status(None, _DEFAULT_SETTINGS, {})
    assert "Пауза перед ответом: 45 сек." in text


def test_format_status_debounce_custom_value():
    settings = {**_DEFAULT_SETTINGS, "debounce_seconds": 90}
    text = format_status(None, settings, {})
    assert "Пауза перед ответом: 90 сек." in text


def test_format_status_debounce_off():
    settings = {**_DEFAULT_SETTINGS, "debounce_seconds": 0}
    text = format_status(None, settings, {})
    assert "Пауза перед ответом: выключена (отвечает сразу)" in text
