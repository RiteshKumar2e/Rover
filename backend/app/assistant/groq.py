"""Groq chat completions over its official OpenAI-compatible REST API (httpx, no extra SDK).

The API key is read from settings on the server and sent only to Groq. It never appears in responses or logs.
Errors are mapped to ``AssistantError`` with a code and a message safe to show users. Provider bodies and
stack traces are logged with the status code only.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Iterator
from dataclasses import dataclass, field

import httpx

from app.core.config import get_settings

log = logging.getLogger("rover.assistant")
RETRIES = 2  # extra attempts for connection errors and 5xx, only before any text has streamed


class AssistantError(Exception):
    def __init__(self, code: str, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.code, self.message, self.retry_after = code, message, retry_after


@dataclass
class Turn:
    """One model reply: text, any tool calls it asked for, and token usage."""
    text: str = ""
    tool_calls: list[dict] = field(default_factory=list)
    finish_reason: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0


def new_client(timeout: float) -> httpx.Client:
    """Replaced in tests with a client on httpx.MockTransport."""
    return httpx.Client(timeout=httpx.Timeout(timeout, connect=10.0))


def configured() -> bool:
    return bool(get_settings().groq_api_key)


def _error_for(status: int, headers: httpx.Headers) -> AssistantError:
    if status == 401:
        return AssistantError("provider_auth", "The assistant is not configured correctly (the operator's Groq key "
                                               "was rejected). Rover has been told; please try again later.")
    if status == 404:
        return AssistantError("model_unavailable", "The configured AI model is not available. The operator needs to "
                                                   "set GROQ_MODEL to a current Groq model.")
    if status == 429:
        retry = headers.get("retry-after")
        seconds = int(float(retry)) if retry and retry.replace(".", "", 1).isdigit() else None
        return AssistantError("rate_limited", "The assistant is busy right now (AI provider rate limit). "
                                              f"Try again{f' in {seconds} s' if seconds else ' in a minute'}.",
                              seconds)
    if status == 413:
        return AssistantError("too_long", "This conversation is too long for the model. Start a new conversation.")
    return AssistantError("provider_error", "The AI provider had a problem answering. Try again in a moment.")


def stream_chat(messages: list[dict], tools: list[dict] | None = None,
                on_text=None, client: httpx.Client | None = None) -> Turn:
    """Stream one completion. ``on_text(delta)`` receives text as it arrives; tool calls are assembled whole."""
    s = get_settings()
    if not s.groq_api_key:
        raise AssistantError("not_configured", "The Rover AI Assistant is not set up on this installation yet "
                                               "(GROQ_API_KEY is empty).")
    body = {"model": s.groq_model, "messages": messages, "stream": True, "max_tokens": s.groq_max_tokens,
            "temperature": s.groq_temperature, "stream_options": {"include_usage": True}}
    if tools:
        body["tools"], body["tool_choice"] = tools, "auto"
    headers = {"Authorization": f"Bearer {s.groq_api_key}", "Content-Type": "application/json"}
    own = client is None
    client = client or new_client(s.groq_timeout_seconds)
    try:
        for attempt in range(RETRIES + 1):
            turn, streamed = Turn(), False
            try:
                with client.stream("POST", f"{s.groq_api_url.rstrip('/')}/chat/completions", json=body,
                                   headers=headers) as resp:
                    if resp.status_code >= 400:
                        resp.read()
                        log.warning("groq answered HTTP %s", resp.status_code)
                        err = _error_for(resp.status_code, resp.headers)
                        if resp.status_code >= 500 and attempt < RETRIES:
                            time.sleep(1.5 * (attempt + 1))
                            continue
                        raise err
                    calls: dict[int, dict] = {}
                    for line in resp.iter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data)
                        except ValueError:
                            raise AssistantError("provider_error", "The AI provider sent an unreadable reply.") from None
                        usage = chunk.get("usage") or (chunk.get("x_groq") or {}).get("usage")
                        if usage:
                            turn.prompt_tokens = usage.get("prompt_tokens", 0) or 0
                            turn.completion_tokens = usage.get("completion_tokens", 0) or 0
                        for choice in chunk.get("choices") or []:
                            delta = choice.get("delta") or {}
                            if delta.get("content"):
                                streamed = True
                                turn.text += delta["content"]
                                if on_text:
                                    on_text(delta["content"])
                            for tc in delta.get("tool_calls") or []:
                                slot = calls.setdefault(tc.get("index", 0), {"id": "", "name": "", "arguments": ""})
                                slot["id"] = tc.get("id") or slot["id"]
                                fn = tc.get("function") or {}
                                slot["name"] += fn.get("name") or ""
                                slot["arguments"] += fn.get("arguments") or ""
                            if choice.get("finish_reason"):
                                turn.finish_reason = choice["finish_reason"]
                    turn.tool_calls = [calls[i] for i in sorted(calls)]
                    return turn
            except httpx.TimeoutException:
                if attempt < RETRIES and not streamed:
                    continue
                raise AssistantError("timeout", "The AI provider took too long to answer. Try again.") from None
            except httpx.TransportError as exc:
                log.warning("groq connection failed: %s", type(exc).__name__)
                if attempt < RETRIES and not streamed:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise AssistantError("provider_unreachable", "The AI provider cannot be reached right now. "
                                                             "Try again in a few minutes.") from None
        raise AssistantError("provider_error", "The AI provider had a problem answering. Try again in a moment.")
    finally:
        if own:
            client.close()
