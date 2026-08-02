from database.templates_repo import (
    delete_template,
    get_template_by_id,
    list_templates,
    upsert_template,
)

OWNER = 777


def test_upsert_template_creates_row():
    upsert_template(OWNER, "hello", "Hi there!")
    templates = list_templates(OWNER)
    assert len(templates) == 1
    assert templates[0]["name"] == "hello"
    assert templates[0]["text"] == "Hi there!"


def test_upsert_template_updates_text_without_duplicating():
    upsert_template(OWNER, "hello", "Version one")
    upsert_template(OWNER, "hello", "Version two")

    templates = [t for t in list_templates(OWNER) if t["name"] == "hello"]
    assert len(templates) == 1
    assert templates[0]["text"] == "Version two"


def test_delete_template_returns_true_when_found():
    upsert_template(OWNER, "bye", "Goodbye!")
    assert delete_template(OWNER, "bye") is True
    assert delete_template(OWNER, "bye") is False  # already gone


def test_delete_template_returns_false_when_not_found():
    assert delete_template(OWNER, "does-not-exist") is False


def test_get_template_by_id_returns_none_for_missing():
    assert get_template_by_id(999999) is None


def test_get_template_by_id_returns_row():
    upsert_template(OWNER, "out_of_office", "I'm away.")
    templates = list_templates(OWNER)
    tid = next(t["id"] for t in templates if t["name"] == "out_of_office")
    row = get_template_by_id(tid)
    assert row["text"] == "I'm away."


def test_list_templates_scoped_to_owner_and_ordered_by_name():
    upsert_template(OWNER, "zzz", "z")
    upsert_template(OWNER, "aaa", "a")
    upsert_template(9999, "other_owner_template", "nope")

    names = [t["name"] for t in list_templates(OWNER)]
    assert names == sorted(names)
    assert "other_owner_template" not in names
