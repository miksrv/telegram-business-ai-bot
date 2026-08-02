from database.style_repo import get_contact_style, save_contact_style


def test_get_contact_style_none_when_missing():
    assert get_contact_style(12345) is None


def test_save_contact_style_creates_row():
    save_contact_style(111, "conn-1", "Casual and brief.", 5)
    row = get_contact_style(111)
    assert row["style_summary"] == "Casual and brief."
    assert row["msg_count"] == 5
    assert row["connection_id"] == "conn-1"


def test_save_contact_style_upserts_without_duplicating():
    save_contact_style(222, "conn-1", "First version.", 5)
    save_contact_style(222, "conn-1", "Updated version.", 25)

    row = get_contact_style(222)
    assert row["style_summary"] == "Updated version."
    assert row["msg_count"] == 25
