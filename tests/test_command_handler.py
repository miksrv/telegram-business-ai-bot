import pytest

from config.settings import DEFAULT_DEBOUNCE_SECONDS, MAX_CONTEXT_CHARS, OWNER_ID
from database.conversations_repo import upsert_conversation
from database.settings_repo import get_settings, upsert_connection
from database.templates_repo import upsert_template
from handlers.command_handler import _HELP_TEXT, register_command_handlers
from tests._helpers import FakeBot, FakeMessage

NOT_OWNER = OWNER_ID + 1


@pytest.fixture
def bot():
    b = FakeBot()
    register_command_handlers(b)
    return b


def _cmd(bot, command, text, user_id=OWNER_ID):
    bot.command_handlers[command](FakeMessage(text=text, user_id=user_id))


# --------------------------------------------------
# owner-only enforcement
# --------------------------------------------------


def test_owner_only_ignores_non_owner(bot):
    _cmd(bot, "help", "/help", user_id=NOT_OWNER)
    assert bot.sent == []


def test_help_and_start_send_help_text(bot):
    _cmd(bot, "start", "/start")
    _cmd(bot, "help", "/help")
    assert bot.sent[0][1] == _HELP_TEXT
    assert bot.sent[1][1] == _HELP_TEXT


# --------------------------------------------------
# /status
# --------------------------------------------------


def test_status_without_connection(bot):
    _cmd(bot, "status", "/status")
    assert "❌ Нет подключения" in bot.sent[-1][1]


def test_status_with_active_connection(bot):
    upsert_connection("conn-1", OWNER_ID, can_reply=True, is_active=True)
    _cmd(bot, "status", "/status")
    text = bot.sent[-1][1]
    assert "✅ Активно" in text
    assert "🤖 <b>Статус ассистента</b>" in text


# --------------------------------------------------
# /autoreply
# --------------------------------------------------


def test_autoreply_missing_arg_shows_usage(bot):
    _cmd(bot, "autoreply", "/autoreply")
    assert "Использование" in bot.sent[-1][1]


def test_autoreply_invalid_arg_shows_usage(bot):
    _cmd(bot, "autoreply", "/autoreply maybe")
    assert "Использование" in bot.sent[-1][1]


def test_autoreply_on_persists_setting(bot):
    _cmd(bot, "autoreply", "/autoreply on")
    assert "включён" in bot.sent[-1][1]
    assert get_settings(OWNER_ID)["auto_reply"] == 1


def test_autoreply_off_persists_setting(bot):
    _cmd(bot, "autoreply", "/autoreply on")
    _cmd(bot, "autoreply", "/autoreply off")
    assert "выключен" in bot.sent[-1][1]
    assert get_settings(OWNER_ID)["auto_reply"] == 0


# --------------------------------------------------
# /hours
# --------------------------------------------------


def test_hours_missing_arg_shows_usage(bot):
    _cmd(bot, "hours", "/hours")
    assert "Использование" in bot.sent[-1][1]


def test_hours_off_clears_settings(bot):
    _cmd(bot, "hours", "/hours 09:00-18:00")
    _cmd(bot, "hours", "/hours off")
    assert "снято" in bot.sent[-1][1]
    settings = get_settings(OWNER_ID)
    assert settings["hours_start"] is None
    assert settings["hours_end"] is None


def test_hours_missing_dash_shows_format_error(bot):
    _cmd(bot, "hours", "/hours 0900")
    assert "Формат" in bot.sent[-1][1]


def test_hours_invalid_values_rejected(bot):
    _cmd(bot, "hours", "/hours 25:00-18:00")
    assert "Неверный формат" in bot.sent[-1][1]


def test_hours_valid_range_persists(bot):
    _cmd(bot, "hours", "/hours 09:00-18:00")
    assert "✅ Рабочие часы" in bot.sent[-1][1]
    settings = get_settings(OWNER_ID)
    assert settings["hours_start"] == "09:00"
    assert settings["hours_end"] == "18:00"


# --------------------------------------------------
# /timezone
# --------------------------------------------------


def test_timezone_missing_arg_shows_usage(bot):
    _cmd(bot, "timezone", "/timezone")
    assert "Использование" in bot.sent[-1][1]


def test_timezone_invalid_format_rejected(bot):
    _cmd(bot, "timezone", "/timezone abc")
    assert "Неверный формат" in bot.sent[-1][1]


def test_timezone_out_of_range_rejected(bot):
    _cmd(bot, "timezone", "/timezone +20")
    assert "Неверный формат" in bot.sent[-1][1]


def test_timezone_valid_persists_minutes(bot):
    _cmd(bot, "timezone", "/timezone +3")
    assert get_settings(OWNER_ID)["tz_offset_minutes"] == 180
    assert "UTC+3" in bot.sent[-1][1]


def test_timezone_fractional_persists_minutes(bot):
    _cmd(bot, "timezone", "/timezone +5.5")
    assert get_settings(OWNER_ID)["tz_offset_minutes"] == 330


# --------------------------------------------------
# /debounce
# --------------------------------------------------


def test_debounce_missing_arg_shows_current_value(bot):
    _cmd(bot, "debounce", "/debounce")
    assert f"Сейчас: {DEFAULT_DEBOUNCE_SECONDS} сек." in bot.sent[-1][1]


def test_debounce_invalid_arg_rejected(bot):
    _cmd(bot, "debounce", "/debounce soon")
    assert "Неверный формат" in bot.sent[-1][1]


def test_debounce_out_of_range_rejected(bot):
    _cmd(bot, "debounce", "/debounce 9999")
    assert "Неверный формат" in bot.sent[-1][1]


def test_debounce_negative_rejected(bot):
    _cmd(bot, "debounce", "/debounce -5")
    assert "Неверный формат" in bot.sent[-1][1]


def test_debounce_valid_value_persists(bot):
    _cmd(bot, "debounce", "/debounce 90")
    assert "✅" in bot.sent[-1][1]
    assert "90 сек" in bot.sent[-1][1]
    assert get_settings(OWNER_ID)["debounce_seconds"] == 90


def test_debounce_off_disables_it(bot):
    _cmd(bot, "debounce", "/debounce off")
    assert "выключена" in bot.sent[-1][1]
    assert get_settings(OWNER_ID)["debounce_seconds"] == 0


def test_debounce_zero_persists_as_off(bot):
    _cmd(bot, "debounce", "/debounce 0")
    assert "выключена" in bot.sent[-1][1]
    assert get_settings(OWNER_ID)["debounce_seconds"] == 0


# --------------------------------------------------
# /context
# --------------------------------------------------


def test_context_show_when_unset(bot):
    _cmd(bot, "context", "/context")
    assert "Контекст не задан" in bot.sent[-1][1]


def test_context_show_when_set(bot):
    _cmd(bot, "context", "/context I run a photo studio")
    _cmd(bot, "context", "/context")
    assert "Личный контекст:" in bot.sent[-1][1]
    assert "I run a photo studio" in bot.sent[-1][1]


def test_context_too_long_rejected(bot):
    _cmd(bot, "context", "/context " + ("x" * (MAX_CONTEXT_CHARS + 1)))
    assert "Слишком длинный" in bot.sent[-1][1]
    assert get_settings(OWNER_ID)["business_context"] is None


def test_context_set_persists_and_confirms(bot):
    _cmd(bot, "context", "/context Reply briefly and to the point.")
    assert "✅ Личный контекст сохранён." in bot.sent[-1][1]
    assert get_settings(OWNER_ID)["business_context"] == "Reply briefly and to the point."


# --------------------------------------------------
# /pending
# --------------------------------------------------


def test_pending_empty(bot):
    _cmd(bot, "pending", "/pending")
    assert "Нет чатов" in bot.sent[-1][1]


def test_pending_lists_conversations(bot):
    upsert_conversation("conn-1", 100, 1, "Anna", "anna", pending=True)
    upsert_conversation("conn-1", 101, 2, "Bob", None, pending=True)
    _cmd(bot, "pending", "/pending")
    text = bot.sent[-1][1]
    assert "Anna" in text
    assert "@anna" in text
    assert "Bob" in text


def test_pending_truncates_after_twenty(bot):
    for i in range(21):
        upsert_conversation("conn-1", 1000 + i, i, f"User{i}", None, pending=True)
    _cmd(bot, "pending", "/pending")
    assert "...и ещё 1" in bot.sent[-1][1]


# --------------------------------------------------
# /template
# --------------------------------------------------


def test_template_no_subcommand_shows_usage(bot):
    _cmd(bot, "template", "/template")
    assert "Команды шаблонов" in bot.sent[-1][1]


def test_template_list_empty(bot):
    _cmd(bot, "template", "/template list")
    assert "Шаблонов нет" in bot.sent[-1][1]


def test_template_list_with_entries(bot):
    upsert_template(OWNER_ID, "hello", "Hi there!")
    _cmd(bot, "template", "/template list")
    assert "hello" in bot.sent[-1][1]
    assert "Hi there!" in bot.sent[-1][1]


def test_template_add_missing_name_and_text_shows_usage(bot):
    _cmd(bot, "template", "/template add")
    assert "Использование" in bot.sent[-1][1]


def test_template_add_missing_text_prompts_for_both(bot):
    _cmd(bot, "template", "/template add hello")
    assert "Укажи имя и текст шаблона." in bot.sent[-1][1]


def test_template_add_success(bot):
    _cmd(bot, "template", "/template add hello Hi there, thanks for reaching out!")
    assert "сохранён" in bot.sent[-1][1]
    _cmd(bot, "template", "/template list")
    assert "Hi there, thanks for reaching out!" in bot.sent[-1][1]


def test_template_del_missing_name_shows_usage(bot):
    _cmd(bot, "template", "/template del")
    assert "Использование" in bot.sent[-1][1]


def test_template_del_success(bot):
    upsert_template(OWNER_ID, "hello", "Hi there!")
    _cmd(bot, "template", "/template del hello")
    assert "удалён" in bot.sent[-1][1]


def test_template_del_not_found(bot):
    _cmd(bot, "template", "/template del does-not-exist")
    assert "не найден" in bot.sent[-1][1]


def test_template_unknown_subcommand(bot):
    _cmd(bot, "template", "/template frobnicate")
    assert "Неизвестная подкоманда" in bot.sent[-1][1]
