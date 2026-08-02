import core.brain as brain
from config.settings import MAX_INPUT_CHARS, MAX_REPLY_TOKENS
from core.llm import llm_engine


def _patch_complete(monkeypatch, fake):
    monkeypatch.setattr(llm_engine, "complete", fake)


# --------------------------------------------------
# _call_llm
# --------------------------------------------------


def test_call_llm_returns_none_on_exception(monkeypatch):
    def boom(messages, **kw):
        raise RuntimeError("network exploded")

    _patch_complete(monkeypatch, boom)
    assert brain._call_llm("text", [{"role": "user", "content": "hi"}], 10, 0.5) is None


def test_call_llm_returns_content_on_success(monkeypatch):
    _patch_complete(monkeypatch, lambda messages, **kw: "hello there")
    assert brain._call_llm("text", [{"role": "user", "content": "hi"}], 10, 0.5) == "hello there"


# --------------------------------------------------
# generate_reply
# --------------------------------------------------


def test_generate_reply_builds_system_prompt_with_context_and_style(monkeypatch):
    captured = {}

    def fake_complete(messages, *, kind, temperature, max_tokens):
        captured.update(kind=kind, temperature=temperature, max_tokens=max_tokens, messages=messages)
        return "Sure, I'll get back to you."

    _patch_complete(monkeypatch, fake_complete)

    result = brain.generate_reply("Do you have this in stock?", [], "I run a photo studio.", "Be casual and brief.")

    assert result == "Sure, I'll get back to you."
    assert captured["kind"] == "text"
    assert captured["max_tokens"] == MAX_REPLY_TOKENS
    system_msg = captured["messages"][0]
    assert system_msg["role"] == "system"
    assert "I run a photo studio." in system_msg["content"]
    assert "Be casual and brief." in system_msg["content"]
    assert captured["messages"][-1] == {"role": "user", "content": "Do you have this in stock?"}


def test_generate_reply_maps_history_roles(monkeypatch):
    captured = {}
    _patch_complete(monkeypatch, lambda messages, **kw: captured.setdefault("messages", messages) or "ok")

    history = [
        {"role": "user", "text": "hi"},
        {"role": "owner", "text": "hey there"},
        {"role": "assistant", "text": "welcome back"},
    ]
    brain.generate_reply("new question", history, None)

    roles = [m["role"] for m in captured["messages"]]
    # system, then user/owner->assistant mapped, then the new user turn
    assert roles == ["system", "user", "assistant", "assistant", "user"]


def test_generate_reply_does_not_duplicate_last_history_message(monkeypatch):
    captured = {}
    _patch_complete(monkeypatch, lambda messages, **kw: captured.setdefault("messages", messages) or "ok")

    history = [{"role": "user", "text": "already saved"}]
    brain.generate_reply("already saved", history, None)

    # Should not append "already saved" twice
    user_turns = [m for m in captured["messages"] if m["role"] == "user"]
    assert len(user_turns) == 1


def test_generate_reply_truncates_long_input(monkeypatch):
    captured = {}
    _patch_complete(monkeypatch, lambda messages, **kw: captured.setdefault("messages", messages) or "ok")

    long_text = "x" * (MAX_INPUT_CHARS + 500)
    brain.generate_reply(long_text, [], None)

    assert captured["messages"][-1]["content"] == long_text[:MAX_INPUT_CHARS]


def test_generate_reply_returns_none_on_llm_failure(monkeypatch):
    _patch_complete(monkeypatch, lambda messages, **kw: (_ for _ in ()).throw(RuntimeError("down")))
    assert brain.generate_reply("hi", [], None) is None


# --------------------------------------------------
# analyze_style
# --------------------------------------------------


def test_analyze_style_skips_when_not_enough_owner_turns(monkeypatch):
    calls = []
    _patch_complete(monkeypatch, lambda messages, **kw: calls.append(1) or "should not be used")

    history = [{"role": "user", "text": "hi"}, {"role": "owner", "text": "hello"}]
    assert brain.analyze_style(history) is None
    assert calls == []


def test_analyze_style_calls_fast_model_when_enough_turns(monkeypatch):
    captured = {}

    def fake_complete(messages, *, kind, temperature, max_tokens):
        captured.update(kind=kind, temperature=temperature, max_tokens=max_tokens)
        # The real llm_engine.complete() already strips whitespace (each
        # provider does it before returning) — analyze_style doesn't re-strip.
        return "When writing to this person, match this style: casual."

    _patch_complete(monkeypatch, fake_complete)

    history = [
        {"role": "user", "text": "hi"},
        {"role": "owner", "text": "hello"},
        {"role": "user", "text": "how much?"},
        {"role": "assistant", "text": "5000 rub"},
    ]
    result = brain.analyze_style(history)

    assert result == "When writing to this person, match this style: casual."
    assert captured["kind"] == "fast"
    assert captured["max_tokens"] == 150


def test_analyze_style_returns_none_on_failure(monkeypatch):
    _patch_complete(monkeypatch, lambda messages, **kw: None)
    history = [
        {"role": "user", "text": "hi"},
        {"role": "owner", "text": "hello"},
        {"role": "user", "text": "how much?"},
        {"role": "assistant", "text": "5000 rub"},
    ]
    assert brain.analyze_style(history) is None


# --------------------------------------------------
# classify_message
# --------------------------------------------------


def test_classify_message_valid_label(monkeypatch):
    _patch_complete(monkeypatch, lambda messages, **kw: "inquiry")
    assert brain.classify_message("Do you have this?") == "inquiry"


def test_classify_message_strips_and_lowercases(monkeypatch):
    _patch_complete(monkeypatch, lambda messages, **kw: "  Order.  ")
    assert brain.classify_message("I want to buy this") == "order"


def test_classify_message_invalid_label_falls_back_to_other(monkeypatch):
    _patch_complete(monkeypatch, lambda messages, **kw: "not-a-real-category")
    assert brain.classify_message("random text") == "other"


def test_classify_message_llm_failure_falls_back_to_other(monkeypatch):
    _patch_complete(monkeypatch, lambda messages, **kw: (_ for _ in ()).throw(RuntimeError("down")))
    assert brain.classify_message("random text") == "other"


def test_classify_message_uses_fast_model(monkeypatch):
    captured = {}

    def fake_complete(messages, *, kind, temperature, max_tokens):
        captured.update(kind=kind, max_tokens=max_tokens)
        return "spam"

    _patch_complete(monkeypatch, fake_complete)
    brain.classify_message("buy cheap watches now")

    assert captured["kind"] == "fast"
    assert captured["max_tokens"] == 10
