from core.prompts import (
    get_business_reply_prompt,
    get_classification_prompt,
    get_style_analysis_prompt,
)


def test_business_reply_prompt_without_context_or_style():
    prompt = get_business_reply_prompt(None, None)
    assert "Business context:" not in prompt
    assert "STRICT GROUNDING RULE" in prompt
    assert "Do NOT reveal you are an AI" in prompt


def test_business_reply_prompt_includes_context_and_style():
    prompt = get_business_reply_prompt("I run a photo studio.", "Match a casual, brief tone.")
    assert "I run a photo studio." in prompt
    assert "Match a casual, brief tone." in prompt


def test_style_analysis_prompt_includes_conversation():
    conversation = "[Owner]: hey\n[Customer]: hi there"
    prompt = get_style_analysis_prompt(conversation)
    assert conversation in prompt
    assert "match this style" in prompt.lower()


def test_classification_prompt_includes_message_and_categories():
    prompt = get_classification_prompt("Do you have this in stock?")
    assert "Do you have this in stock?" in prompt
    for category in ("inquiry", "order", "complaint", "spam", "greeting", "other"):
        assert category in prompt
