# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Running the bot

```bash
# Local development (Docker)
docker compose up --build

# Direct (requires venv with requirements.txt installed)
python main.py

# Raspberry Pi (systemd)
sudo systemctl start telegram-business-bot
sudo journalctl -u telegram-business-bot -f
```

Copy `.env.example` to `.env` and fill in `BOT_TOKEN`, `OWNER_ID`, and the API key for your chosen `LLM_ENGINE` (`OPENAI_API_KEY` by default, or `GROQ_API_KEY` if `LLM_ENGINE=groq`) before running.
Optional: `LOG_LEVEL` (default `INFO`).

## Testing

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest tests/ -v
```

Root `conftest.py` sets fake required env vars before any project module is imported (`config/settings.py` validates them at import time). `tests/conftest.py` gives every test an isolated temp-file SQLite DB via an autouse fixture, so the suite never touches the real `data/business_bot.db`. `tests/_helpers.py` has `FakeBot`/`FailingBot` doubles that capture telebot-style handler registrations and outgoing calls, used to test `handlers/*` without a real Telegram connection. `config/settings.py`'s import-time validation (`tests/test_settings_validation.py`) is tested via subprocess, since the module is already imported once for the whole test session. CI (`.github/workflows/tests.yml`) runs the suite on push to `main` and on PRs targeting it.

## Architecture

This is a **Telegram Business Bot** — it receives `business_message` updates (messages sent to the owner's Telegram account) and can auto-reply on the owner's behalf using a pluggable LLM engine (OpenAI or Groq). Unlike a regular bot, replies go out via `bot.send_message(..., business_connection_id=conn_id)`, not to the bot's own chat.

It uses **pyTelegramBotAPI (`telebot`)** in long-polling mode (no webhooks). `main.py` runs `bot.infinity_polling()` inside a crash-restart loop with `allowed_updates` scoped to message/callback/business updates, plus SIGINT/SIGTERM handlers that close the DB cleanly.

### Module layout

- `main.py` — entrypoint: logging setup, signal handlers, `init_db()`, `init_bot()`, polling loop
- `config/settings.py` — env loading via `require_env()`, `LLM_ENGINE`/API key validation, model IDs, and limit constants
- `services/telegram_service.py` — `init_bot()` constructs the `TeleBot` and registers all three handler groups
- `handlers/` — `business_handler.py` (incoming business updates), `command_handler.py` (owner slash commands), `callback_handler.py` (inline-button callbacks)
- `core/brain.py` — builds prompts/messages arrays, delegates the actual model call to `core/llm`; `core/prompts.py` — all prompt templates
- `core/llm/` — pluggable LLM engine: `engine.py` (`LLMEngine`, picks the active provider from `LLM_ENGINE`, quota fallback), `base.py` (`LLMProvider` interface + shared HTTP session/retry helper), `groq_provider.py`, `openai_provider.py`
- `database/` — `db.py` (connection + schema) and one repo module per concern
- `utils/` — `hours.py` (business-hours check), `formatting.py` (notification/status text + keyboards)

### Data flow for incoming customer messages

1. `handlers/business_handler.py::on_business_message` receives `business_message`
2. Looks up the connection; ignores it if missing or `is_active` is false
3. If the sender is the owner: saves the text as an `owner` message, marks chat not pending, returns
4. Otherwise upserts the conversation (pending) and saves the customer message
5. Decides whether to auto-reply: requires non-empty text AND `connection.can_reply` AND (`owner_settings.auto_reply` OR current time is outside configured business hours via `utils/hours.py`)
6. If auto-replying: resolves the contact's writing style (`_get_or_refresh_style`), calls `core/brain.py::generate_reply()`, sends via Telegram API with `business_connection_id`, saves the reply as an `assistant` message
7. Always classifies the message (`classify_message()`) and notifies the owner with an inline keyboard. The notification status reflects auto-replied / AI-failed / awaiting-reply.

`edited_business_message` and `deleted_business_messages` updates are handled but only logged.

### Contact-style learning

The bot adapts its tone per contact. `business_handler._get_or_refresh_style()` reads the cached style from `contact_styles`, and (re)analyzes via `core/brain.py::analyze_style()` when:
- there is no cached style yet and the conversation has ≥ 5 messages (`_MIN_MSGS_FOR_STYLE`), or
- ≥ 20 new messages (`_STYLE_REANALYSIS_INTERVAL`) have arrived since the last analysis.

`analyze_style()` needs ≥ 2 owner/assistant turns (`_MIN_OWNER_REPLIES_FOR_STYLE`), uses the fast model, and returns a short style summary that is injected into the reply system prompt.

### Single-owner design

`OWNER_ID` (env var) is the only Telegram user who can run commands and receive notifications. Business connections from other users are rejected in `on_business_connection`. Settings, templates, and connections in the DB are keyed by `owner_id`.

### Database (SQLite)

Six tables in `data/business_bot.db`, all managed through repo modules (never write raw SQL in handlers):
- `business_connections` — Telegram Business connection IDs with `can_reply` and `is_active` flags (`settings_repo.py`)
- `conversations` — one row per customer chat, tracks `is_pending`, `message_count` (customer messages only, not owner/assistant), user name/username (`conversations_repo.py`)
- `messages` — full message log; roles are `user` (customer), `assistant` (bot auto-reply / template), `owner` (owner's own reply) (`conversations_repo.py`)
- `contact_styles` — per-chat learned writing-style summary + `msg_count` at last analysis (`style_repo.py`)
- `templates` — owner's saved quick-reply texts (`templates_repo.py`)
- `owner_settings` — `auto_reply` flag, business hours (`hours_start`/`hours_end` as `"HH:MM"`), `tz_offset_minutes`, and `business_context` text (`settings_repo.py`)

`database/settings_repo.py::set_setting()` uses an f-string for the column name but only after validating against the `_ALLOWED_SETTINGS` whitelist — this is intentional and safe. `db.py` keeps a single module-level connection (`check_same_thread=False`) shared across telebot's worker threads, opened with `PRAGMA journal_mode=WAL` and `busy_timeout=5000` so concurrent handler threads don't hit "database is locked".

### LLM engine (`core/llm/`)

`core/brain.py` never talks to a cloud API directly — every model call goes through `core/llm.llm_engine.complete(messages, *, kind, temperature, max_tokens)`, where `kind` is `"text"` (main reply generation) or `"fast"` (classification/style analysis), not a literal model name. `LLMEngine.__init__` (`core/llm/engine.py`) picks a provider class from a registry dict keyed by `settings.LLM_ENGINE` (`"openai"`, the default, or `"groq"`) and instantiates it once at import time (module-level `llm_engine` singleton). Each provider (`GroqProvider`, `OpenAIProvider`) owns its own HTTP session, base URL, auth header, and resolves its own text/fast model name for `kind` — `brain.py` is fully decoupled from provider-specific model names. Both providers share the same `build_session`/`post_with_retry` helper in `core/llm/base.py`. **To add a new provider:** add one file implementing `LLMProvider.complete()` and one line in `core/llm/engine.py`'s `_PROVIDERS` dict — nothing in `brain.py` changes.

Only the API key for the active engine is validated at startup (`config/settings.py`); the inactive provider's key may be left blank in `.env`.

**Retries.** `post_with_retry` retries transient connection errors (urllib3 `Retry` adapter for HTTP 500/502/503/504, plus a manual loop for `ConnectionError`/`Timeout`/`ChunkedEncodingError`) and, separately, ordinary rate-limit `429`s — up to 3 attempts with backoff, honoring `Retry-After` when sent. A `429` is only retried when `is_quota_error()` says it is **not** billing exhaustion; a genuine quota `429`/`402` propagates immediately so it reaches the fallback logic below without delay.

**Automatic quota fallback.** If the *other* provider's API key is also filled in, `LLMEngine.__init__` builds it as a standby `fallback_provider` (purely derived from whether `OPENAI_API_KEY`/`GROQ_API_KEY` is non-empty — no separate config toggle). When the active provider's HTTP call fails with billing/quota exhaustion, it raises `core.llm.base.LLMQuotaExceededError` (detected via `is_quota_error()` — HTTP 402, or a 429 whose body carries an OpenAI-style `error.code`/`error.type` like `insufficient_quota`; auth errors like 401 are never treated as quota errors). `LLMEngine.complete()` catches it, logs it, **permanently** swaps `self.provider` to the standby for the rest of the process's lifetime, and retries the same call once. A bot restart re-evaluates `LLM_ENGINE` from scratch. `core/brain.py::_call_llm()` wraps `llm_engine.complete()` in a broad `try/except` and returns `None` on any failure (including quota exhaustion with no fallback configured), so callers fall back gracefully (no reply sent, owner notified with "AI unavailable").

- `generate_reply()` — `kind="text"`; builds a messages array from the last `MAX_HISTORY_MESSAGES` (15) history rows, mapping DB roles `owner`/`assistant` → `assistant`, `user` → `user`. Takes optional `business_context` and `contact_style`, both injected into the system prompt. The prompt enforces a **strict grounding rule**: only answer from the provided business context, otherwise defer ("I'll get back to you shortly").
- `analyze_style()` — `kind="fast"`; returns a 2–4 sentence style guide for one contact.
- `classify_message()` — `kind="fast"`; returns one of: `inquiry`, `order`, `complaint`, `spam`, `greeting`, `other` (validated against a whitelist, defaults to `other`).

Prompt text is centralized in `core/prompts.py` (`get_business_reply_prompt`, `get_style_analysis_prompt`, `get_classification_prompt`).

### Owner commands

Registered in `handlers/command_handler.py` with the `@_owner_only` decorator (silently ignores non-owner users):
- `/start`, `/help` — help text
- `/status` — connection status + today's stats
- `/autoreply on|off` — toggle auto-reply
- `/hours 09:00-18:00` / `/hours off` — set or clear business hours (auto-reply activates outside them; overnight spans supported)
- `/timezone +3` — UTC offset (accepts fractional hours)
- `/context [<text>]` — show or set the business context (max 3000 chars)
- `/pending` — list chats awaiting a reply
- `/template list|add <name> <text>|del <name>` — manage quick-reply templates

When adding a command, register it in `command_handler.py` with `@_owner_only` and route all DB writes through the repo layer.

### Inline callbacks (`handlers/callback_handler.py`)

Callback data uses `:` as separator with a short prefix:
- `tpl_list:{chat_id}:{conn_id}` — show template picker
- `tpl_send:{template_id}:{chat_id}:{conn_id}` — send a specific template
- `ar_now:{chat_id}:{conn_id}` — generate and send an AI reply immediately
- `cancel` — dismiss the inline keyboard

The notification keyboard is built in `utils/formatting.py::build_notification_keyboard` (Template button only if templates exist; Auto-reply button only if not already auto-replied). All callbacks re-check `from_user.id == OWNER_ID` and the connection's `is_active`/`can_reply` flags.
