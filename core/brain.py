import logging

from config.settings import MAX_HISTORY_MESSAGES, MAX_INPUT_CHARS, MAX_REPLY_TOKENS
from core.llm import llm_engine
from core.prompts import (
    get_business_reply_prompt,
    get_classification_prompt,
    get_style_analysis_prompt,
)

_VALID_CLASSIFICATIONS = frozenset(
    {"inquiry", "order", "complaint", "spam", "greeting", "other"}
)

_MIN_OWNER_REPLIES_FOR_STYLE = 2


def _call_llm(kind: str, messages: list, max_tokens: int, temperature: float) -> str | None:
    try:
        return llm_engine.complete(messages, kind=kind, temperature=temperature, max_tokens=max_tokens)
    except Exception as e:
        logging.error("LLM call failed (kind=%s) — no reply sent to customer: %s", kind, e)
        return None


def generate_reply(
    text: str,
    history: list,
    business_context: str | None,
    contact_style: str | None = None,
) -> str | None:
    text = text[:MAX_INPUT_CHARS]
    system = get_business_reply_prompt(business_context, contact_style)

    messages = [{"role": "system", "content": system}]

    for row in history[-MAX_HISTORY_MESSAGES:]:
        role = "assistant" if row["role"] in ("assistant", "owner") else "user"
        messages.append({"role": role, "content": row["text"]})

    if not messages or messages[-1].get("role") != "user" or messages[-1].get("content") != text:
        messages.append({"role": "user", "content": text})

    return _call_llm("text", messages, max_tokens=MAX_REPLY_TOKENS, temperature=0.75)


def analyze_style(history: list) -> str | None:
    """
    Analyzes how the owner communicates with a specific contact.
    Requires at least _MIN_OWNER_REPLIES_FOR_STYLE owner/assistant messages.
    Returns a style summary string or None.
    """
    owner_turns = [r for r in history if r["role"] in ("owner", "assistant")]
    if len(owner_turns) < _MIN_OWNER_REPLIES_FOR_STYLE:
        return None

    lines = []
    for row in history:
        prefix = "[Owner]" if row["role"] in ("owner", "assistant") else "[Customer]"
        lines.append(f"{prefix}: {row['text']}")

    prompt = get_style_analysis_prompt("\n".join(lines))
    result = _call_llm(
        "fast",
        [{"role": "user", "content": prompt}],
        max_tokens=150,
        temperature=0.3,
    )
    return result or None


def classify_message(text: str) -> str:
    prompt = get_classification_prompt(text[:500])
    result = _call_llm(
        "fast",
        [{"role": "user", "content": prompt}],
        max_tokens=10,
        temperature=0.1,
    )
    if result:
        label = result.lower().strip().rstrip(".")
        if label in _VALID_CLASSIFICATIONS:
            return label
    return "other"
