import os

from dotenv import load_dotenv

load_dotenv()


def require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Required environment variable {name!r} is not set")
    return value


BOT_TOKEN = require_env("BOT_TOKEN")
OWNER_ID = int(require_env("OWNER_ID"))

# --------------------------------------------------
# LLM Engine
# --------------------------------------------------
# Selects which cloud LLM core/llm powers the bot with. Only the API key for
# the active engine is required; the other provider's key may be left blank —
# but if both are filled in, the inactive one is kept on standby and the bot
# automatically fails over to it when the active engine runs out of quota
# (see core/llm/engine.py).
# Add a new provider by adding a file under core/llm/ implementing
# LLMProvider and registering it in core/llm/engine.py's _PROVIDERS dict.

LLM_ENGINE = os.getenv("LLM_ENGINE", "openai").strip().lower()

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

if LLM_ENGINE not in ("groq", "openai"):
    raise RuntimeError(f"Unknown LLM_ENGINE '{LLM_ENGINE}', expected 'groq' or 'openai'")
if LLM_ENGINE == "groq" and not GROQ_API_KEY:
    raise RuntimeError("LLM_ENGINE=groq requires GROQ_API_KEY to be set")
if LLM_ENGINE == "openai" and not OPENAI_API_KEY:
    raise RuntimeError("LLM_ENGINE=openai requires OPENAI_API_KEY to be set")

GROQ_MODEL_TEXT = os.getenv("GROQ_MODEL_TEXT", "llama-3.3-70b-versatile")
GROQ_MODEL_FAST = os.getenv("GROQ_MODEL_FAST", "llama-3.1-8b-instant")
OPENAI_MODEL_TEXT = os.getenv("OPENAI_MODEL_TEXT", "gpt-4o-mini")
OPENAI_MODEL_FAST = os.getenv("OPENAI_MODEL_FAST", "gpt-4o-mini")

MAX_HISTORY_MESSAGES = 15
MAX_INPUT_CHARS = 2000
MAX_REPLY_TOKENS = 400
MAX_CONTEXT_CHARS = 3000

# Seconds to wait after a contact's last message before auto-replying, so a
# burst of quick messages gets answered once instead of once per message.
# 0 disables debouncing (reply immediately, as before). Configurable via /debounce.
DEFAULT_DEBOUNCE_SECONDS = 45

BASE_DIR = os.path.dirname(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "data", "business_bot.db")
