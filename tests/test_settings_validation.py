"""
config/settings.py validates required env vars and the active LLM engine's API
key at import time — this can't be tested by monkeypatching os.environ in the
current process, since config.settings (and everything that imports it) is
already loaded once for the whole test session. Each scenario is run in a
fresh subprocess with a clean, explicit environment instead.
"""

import subprocess
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent

_BASE_ENV = {
    "BOT_TOKEN": "fake_bot_token",
    "OWNER_ID": "123456789",
}


def _run(env_overrides, path=None):
    import os

    env = {"PATH": os.environ.get("PATH", "")}
    env.update(_BASE_ENV)
    env.update(env_overrides)
    return subprocess.run(
        [sys.executable, "-c", "import config.settings"],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_missing_bot_token_fails():
    result = _run({"BOT_TOKEN": "", "OPENAI_API_KEY": "x"})
    assert result.returncode != 0
    assert "BOT_TOKEN" in result.stderr


def test_missing_owner_id_fails():
    result = _run({"OWNER_ID": "", "OPENAI_API_KEY": "x"})
    assert result.returncode != 0
    assert "OWNER_ID" in result.stderr


def test_unknown_llm_engine_fails():
    result = _run({"LLM_ENGINE": "anthropic", "OPENAI_API_KEY": "x"})
    assert result.returncode != 0
    assert "Unknown LLM_ENGINE" in result.stderr


def test_openai_engine_without_key_fails():
    result = _run({"LLM_ENGINE": "openai", "OPENAI_API_KEY": ""})
    assert result.returncode != 0
    assert "OPENAI_API_KEY" in result.stderr


def test_groq_engine_without_key_fails():
    result = _run({"LLM_ENGINE": "groq", "GROQ_API_KEY": ""})
    assert result.returncode != 0
    assert "GROQ_API_KEY" in result.stderr


def test_default_engine_is_openai_and_succeeds_with_key():
    result = _run({"OPENAI_API_KEY": "sk-fake"})
    assert result.returncode == 0, result.stderr


def test_groq_engine_succeeds_with_key():
    result = _run({"LLM_ENGINE": "groq", "GROQ_API_KEY": "gsk-fake"})
    assert result.returncode == 0, result.stderr
