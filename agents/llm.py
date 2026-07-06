"""Thin synchronous OpenRouter chat-completions caller for langgraph nodes.

Mirrors the B-1 async `backend/services/llm_client.py` call style (Bearer auth,
OpenAI-compatible /chat/completions, HTTP-Referer attribution) but synchronous,
because langgraph nodes in this package run synchronously.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any

import httpx

DEFAULT_MODEL = "openai/gpt-4o-mini"
DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
REQUEST_TIMEOUT_SECONDS = 120.0

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$")


class LLMError(RuntimeError):
    """Any failure calling the LLM provider."""


class LLMJSONError(LLMError):
    """The model reply could not be parsed into a JSON object."""


def extract_json(text: str) -> dict[str, Any]:
    """Leniently parse a JSON object out of a model reply.

    Strips ```json / ``` code fences, then tries json.loads; on failure falls
    back to slicing from the first '{' to the last '}'. Raises LLMJSONError if
    no JSON object can be recovered or the result is not a dict.
    """
    if not isinstance(text, str) or not text.strip():
        raise LLMJSONError("EMPTY_TEXT")

    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = _FENCE_RE.sub("", cleaned).strip()

    candidates = [cleaned]
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start != -1 and end > start:
        candidates.append(cleaned[start : end + 1])

    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
        raise LLMJSONError("NOT_OBJECT")

    raise LLMJSONError(f"NO_JSON_OBJECT: {cleaned[:80]}")


def call_llm(
    system_prompt: str,
    user_prompt: str,
    *,
    model: str = DEFAULT_MODEL,
    temperature: float = 0.1,
    max_tokens: int = 2048,
    api_key: str | None = None,
    base_url: str = DEFAULT_BASE_URL,
) -> str:
    """Call OpenRouter /chat/completions synchronously and return the content string.

    Reads the API key from the `api_key` argument or the OPENROUTER_API_KEY env
    var. Raises LLMError with a typed code on any non-2xx / malformed response.
    """
    key = api_key or os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise LLMError("MISSING_API_KEY")

    endpoint = base_url.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://jinhyun-an.dev",
        "X-Title": "DocPilot-Agents",
    }
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }

    try:
        resp = httpx.post(
            endpoint, headers=headers, json=payload, timeout=REQUEST_TIMEOUT_SECONDS
        )
    except httpx.HTTPError as exc:
        raise LLMError(f"REQUEST_FAILED: {exc}") from exc

    if resp.status_code in (401, 403):
        raise LLMError("AUTH_FAILED")
    if resp.status_code >= 400:
        raise LLMError(f"PROVIDER_HTTP:{resp.status_code}")

    try:
        data = resp.json()
    except ValueError as exc:
        raise LLMError("EMPTY_CONTENT") from exc

    if isinstance(data, dict) and data.get("error"):
        raise LLMError(f"PROVIDER_STATUS:{data['error']}")

    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMError("EMPTY_CONTENT") from exc

    if not content:
        raise LLMError("EMPTY_CONTENT")
    return content


def call_llm_json(system_prompt: str, user_prompt: str, **kwargs: Any) -> dict[str, Any]:
    """Call the LLM and parse its reply into a JSON object."""
    return extract_json(call_llm(system_prompt, user_prompt, **kwargs))
