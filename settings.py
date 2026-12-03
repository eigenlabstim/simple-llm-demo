"""Configuration for the demo, read from the .env file next to this module.

Everything here is a value the .env can change; nothing in the app hard-codes a number that
lives here.
"""

import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

# The .env file in this folder is the source of truth; a real environment variable still wins,
# so `LLM_MODEL=... python app.py` overrides the file without editing it.
load_dotenv(BASE_DIR / ".env")


def _get(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _get_float(name: str, default: float) -> float:
    try:
        return float(_get(name, str(default)))
    except ValueError:
        return default


def _get_int(name: str, default: int) -> int:
    try:
        return int(_get(name, str(default)))
    except ValueError:
        return default


def _get_bool(name: str, default: bool) -> bool:
    value = _get(name, str(default)).lower()
    return value in ("1", "true", "yes", "on")


def _get_effort(name: str, default: str = "none") -> Any:
    """A reasoning effort that reads as a number stays a number, otherwise it stays a word.

    The word is what this endpoint wants, and `none` is the word that means no thinking. A number stays a
    number for the chat templates that read the numeric form, so the .env can hold either. An empty value
    means the field is left out of the request altogether.
    """
    value = _get(name, default)
    try:
        return int(value)
    except ValueError:
        return value


# -----------------------------------------------------------------------------
# LLM endpoint (OpenAI-compatible chat completions on a local model server)
# -----------------------------------------------------------------------------
LLM_BASE_URL = _get("LLM_BASE_URL", "http://127.0.0.1:8000/v1").rstrip("/")
LLM_MODEL = _get("LLM_MODEL", "stable")
LLM_API_KEY = _get("LLM_API_KEY", "")

# One model per tab, keyed by the tab name, so a walkthrough can send the same prompt to a small
# model on tab 1 and a bigger one on tab 2. Each key falls back to LLM_MODEL when it is not set,
# so a single LLM_MODEL in the .env still works on its own.
LLM_MODELS = {
    "chat": _get("LLM_MODEL_CHAT", LLM_MODEL),
    "tools": _get("LLM_MODEL_TOOL", LLM_MODEL),
    "agent": _get("LLM_MODEL_AGENT", LLM_MODEL),
}

# Low temperature keeps the demo repeatable: the point is to see what the history changes,
# not to watch the model improvise.
LLM_TEMPERATURE = _get_float("LLM_TEMPERATURE", 0.2)
LLM_REQUEST_TIMEOUT = _get_float("LLM_REQUEST_TIMEOUT", 120.0)

# Whether the request carries a `reasoning_effort` field, to see whether it turns thinking off. `none` is
# the word for "no thinking"; an empty value leaves the field out of the request altogether. Only the tool
# calling example sends it, so the other two panels keep the plain request as the comparison.
LLM_REASONING_EFFORT = _get_effort("LLM_REASONING_EFFORT", "none")

# Guard for the agent loop. Reaching it is itself a teaching point: a loop with no cap
# can spin on a tool call forever.
MAX_AGENT_ITERATIONS = _get_int("MAX_AGENT_ITERATIONS", 8)

# The one folder the file tools may touch. Every name the agent gives is resolved against this,
# so anything that lands outside it is refused before anything is opened.
AGENT_WORKSPACE = _get("AGENT_WORKSPACE", str(BASE_DIR / "agent_workspace"))

# -----------------------------------------------------------------------------
# Server
# -----------------------------------------------------------------------------
WEBUI_HOST = _get("WEBUI_HOST", "127.0.0.1")
WEBUI_PORT = _get_int("WEBUI_PORT", 3010)

# One port per launch point, so all four can be open at the same time: app.py on 3010, the single-panel
# pages on 3011, 3012 and 3013.
WEBUI_PORT_CHAT = _get_int("WEBUI_PORT_CHAT", 3011)
WEBUI_PORT_TOOL = _get_int("WEBUI_PORT_TOOL", 3012)
WEBUI_PORT_AGENT = _get_int("WEBUI_PORT_AGENT", 3013)
WEBUI_DEBUG = _get_bool("WEBUI_DEBUG", False)
WEBUI_OPEN_BROWSER = _get_bool("WEBUI_OPEN_BROWSER", True)

# Terminal debug output ([REQUEST], [RESPONSE], [TOOL]).
DEBUG_MODE = _get_bool("DEBUG", WEBUI_DEBUG)
