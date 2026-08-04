import pytest

from config.settings import DEFAULT_DEBOUNCE_SECONDS
from database.settings_repo import (
    get_active_connections,
    get_connection,
    get_settings,
    set_setting,
    upsert_connection,
)

OWNER = 555


def test_get_settings_returns_defaults_when_no_row():
    settings = get_settings(OWNER)
    assert settings["auto_reply"] is False
    assert settings["hours_start"] is None
    assert settings["hours_end"] is None
    assert settings["tz_offset_minutes"] == 0
    assert settings["business_context"] is None
    assert settings["debounce_seconds"] == DEFAULT_DEBOUNCE_SECONDS
    assert settings["owner_id"] == OWNER


def test_set_setting_persists_value():
    set_setting(OWNER, "auto_reply", True)
    assert get_settings(OWNER)["auto_reply"] == 1

    set_setting(OWNER, "business_context", "I run a photo studio")
    assert get_settings(OWNER)["business_context"] == "I run a photo studio"


def test_debounce_seconds_defaults_and_persists():
    row = get_settings(OWNER)
    assert row["debounce_seconds"] == DEFAULT_DEBOUNCE_SECONDS

    set_setting(OWNER, "debounce_seconds", 0)
    assert get_settings(OWNER)["debounce_seconds"] == 0

    set_setting(OWNER, "debounce_seconds", 90)
    assert get_settings(OWNER)["debounce_seconds"] == 90


def test_set_setting_updates_existing_row_without_duplicating():
    set_setting(OWNER, "hours_start", "09:00")
    set_setting(OWNER, "hours_end", "18:00")
    settings = get_settings(OWNER)
    assert settings["hours_start"] == "09:00"
    assert settings["hours_end"] == "18:00"


def test_set_setting_rejects_unknown_key():
    with pytest.raises(ValueError):
        set_setting(OWNER, "not_a_real_setting", "x")


def test_upsert_connection_inserts_new_row():
    upsert_connection("conn-a", OWNER, can_reply=True, is_active=True)
    row = get_connection("conn-a")
    assert row["owner_id"] == OWNER
    assert row["can_reply"] == 1
    assert row["is_active"] == 1


def test_upsert_connection_updates_existing_row():
    upsert_connection("conn-b", OWNER, can_reply=True, is_active=True)
    upsert_connection("conn-b", OWNER, can_reply=False, is_active=False)
    row = get_connection("conn-b")
    assert row["can_reply"] == 0
    assert row["is_active"] == 0


def test_get_connection_returns_none_for_missing():
    assert get_connection("does-not-exist") is None


def test_get_active_connections_filters_by_owner_and_active():
    upsert_connection("conn-active", OWNER, can_reply=True, is_active=True)
    upsert_connection("conn-inactive", OWNER, can_reply=True, is_active=False)
    upsert_connection("conn-other-owner", 999, can_reply=True, is_active=True)

    rows = get_active_connections(OWNER)
    ids = {r["connection_id"] for r in rows}
    assert "conn-active" in ids
    assert "conn-inactive" not in ids
    assert "conn-other-owner" not in ids
