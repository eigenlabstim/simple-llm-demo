"""OpenAI-compatible chat completions client.

Stateless by design. The app owns the transcript, so a message edited in the UI is what
gets sent next. A client that kept its own copy of the history would hide exactly the
thing this demo is trying to show - that the whole conversation is re-sent on every turn.
"""

import asyncio
import json
import time
from typing import Any, Callable, Dict, List, Optional

import aiohttp

import settings

# A request that cannot even reach the server should fail quickly; the long allowance in
# LLM_REQUEST_TIMEOUT is for the server thinking, not for a dead connection.
CONNECT_TIMEOUT = 10.0

COLORS = {
    "REQUEST": "\033[95m",
    "RESPONSE": "\033[96m",
    "TOOL": "\033[93m",
    "ERROR": "\033[91m",
    "RESET": "\033[0m",
}


def debug_print(category: str, message: str, data: Any = None) -> None:
    if not settings.DEBUG_MODE:
        return
    color = COLORS.get(category, "")
    print(f"{color}[{category}]{COLORS['RESET']} {message}", flush=True)
    if data is not None:
        text = json.dumps(data, indent=2, default=str) if isinstance(data, (dict, list)) else str(data)
        print(f"  {color}| {text[:600]}", flush=True)


class LLMClient:
    """Thin client over one OpenAI-compatible endpoint."""

    def __init__(self, base_url: str = None, model: str = None, api_key: str = None,
                 temperature: float = None, timeout: float = None,
                 event_sink: Optional[Callable] = None) -> None:
        self.base_url = (base_url or settings.LLM_BASE_URL).rstrip("/")
        self.model = model or settings.LLM_MODEL
        self.api_key = api_key if api_key is not None else settings.LLM_API_KEY
        self.temperature = settings.LLM_TEMPERATURE if temperature is None else temperature
        self.timeout = timeout or settings.LLM_REQUEST_TIMEOUT
        self.event_sink = event_sink

    def _headers(self) -> Dict[str, str]:
        headers = {"Content-Type": "application/json"}
        # Only sent when a key is configured, so unauthenticated local servers
        # (llama.cpp, Ollama, vLLM without auth) still work.
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def build_payload(self, messages: List[Dict[str, Any]],
                      tools: Optional[List[Dict[str, Any]]] = None,
                      temperature: Optional[float] = None,
                      model: Optional[str] = None,
                      reasoning_effort: Optional[Any] = None) -> Dict[str, Any]:
        """The exact JSON body a request will use. The UI shows this in the wire view.

        `model` is the per-tab model from the .env; without one the client's own default is used,
        so the wire view shows the model that would really be called. `reasoning_effort` is left out
        entirely when nothing is given, so a panel that does not set one sends the plain request.
        """
        payload: Dict[str, Any] = {
            "model": model or self.model,
            "messages": messages,
            "temperature": self.temperature if temperature is None else temperature,
        }
        # Checked against None and "", not truthiness: an empty value means "send no field", and a numeric
        # effort of 0 would read as false to a plain `if reasoning_effort:`.
        if reasoning_effort is not None and reasoning_effort != "":
            payload["reasoning_effort"] = reasoning_effort
        if tools:
            payload["tools"] = tools
        return payload

    async def check(self) -> Optional[List[str]]:
        """Ask the server for its model list. None means the endpoint did not answer."""
        try:
            async with aiohttp.ClientSession(headers=self._headers()) as session:
                async with session.get(f"{self.base_url}/models",
                                       timeout=aiohttp.ClientTimeout(total=CONNECT_TIMEOUT)) as response:
                    if response.status != 200:
                        return None
                    data = await response.json()
                    return [m.get("id", "") for m in data.get("data", [])]
        except (aiohttp.ClientError, asyncio.TimeoutError):
            return None

    async def chat(self, messages: List[Dict[str, Any]],
                   tools: Optional[List[Dict[str, Any]]] = None,
                   *, label: str = "", model: Optional[str] = None,
                   reasoning_effort: Optional[Any] = None) -> Dict[str, Any]:
        """One chat completion. Returns the request that was sent as well as the reply.

        The payload is included in the result so the caller can log *what was actually
        sent*, not what it intended to send - that distinction is what makes editing a
        past message visible.
        """
        payload = self.build_payload(messages, tools, model=model, reasoning_effort=reasoning_effort)
        debug_print("REQUEST", f"{label or 'chat completion'}", payload)

        start = time.time()
        try:
            async with aiohttp.ClientSession(headers=self._headers()) as session:
                # `total` covers the whole request, including the time the server spends generating the
                # answer, so a long completion is bounded by the same number as a stuck connection. The
                # connect part is separate so a dead endpoint fails in seconds instead of the full limit.
                async with session.post(f"{self.base_url}/chat/completions", json=payload,
                                       timeout=aiohttp.ClientTimeout(total=self.timeout,
                                                                     connect=CONNECT_TIMEOUT)) as response:
                    if response.status != 200:
                        body = (await response.text())[:500]
                        debug_print("ERROR", f"HTTP {response.status}", body)
                        return {"ok": False, "error": f"HTTP {response.status}: {body}", "payload": payload}
                    data = await response.json()
        except asyncio.TimeoutError:
            took = time.time() - start
            debug_print("ERROR", f"timed out after {took:.1f}s (limit {self.timeout:.0f}s)")
            return {"ok": False, "error": f"Timed out after {took:.1f}s against the {self.timeout:.0f}s limit "
                                          f"(LLM_REQUEST_TIMEOUT). The server was still generating the answer.",
                    "payload": payload}
        except aiohttp.ClientError as exc:
            debug_print("ERROR", f"request failed ({time.time() - start:.2f}s)", str(exc))
            return {"ok": False, "error": f"Could not reach {self.base_url}: {exc}", "payload": payload}

        elapsed = time.time() - start
        try:
            choice = data["choices"][0]
        except (KeyError, IndexError):
            return {"ok": False, "error": f"Unexpected response shape: {json.dumps(data)[:300]}",
                    "payload": payload}

        message = choice.get("message") or {}
        usage = data.get("usage") or {}
        result = {
            "ok": True,
            "payload": payload,
            "message": message,
            "content": message.get("content") or "",
            "tool_calls": message.get("tool_calls") or [],
            "finish_reason": choice.get("finish_reason"),
            "usage": usage,
            "model": data.get("model") or model or self.model,
            "elapsed": elapsed,
        }
        debug_print("RESPONSE", f"{result['finish_reason']} in {elapsed:.2f}s "
                                f"({usage.get('prompt_tokens', '?')} in / {usage.get('completion_tokens', '?')} out)",
                    message)
        if self.event_sink:
            try:
                self.event_sink("request", result)
            except Exception as exc:  # a status line must not take the turn down
                debug_print("ERROR", f"event sink failed: {exc}")
        return result
