"""Minimal client for any OpenAI-compatible chat endpoint (no SDK needed)."""
from __future__ import annotations

import json
import re
import urllib.request

from .config import AISettings


class LLMUnavailable(RuntimeError):
    pass


def chat_json(ai: AISettings, system: str, user: str, timeout: int = 120) -> object:
    """Send a chat request and parse the JSON in the reply.

    Raises LLMUnavailable if no key is set or the call fails, so callers can fall
    back to heuristics and the tool still works with zero paid services.
    """
    is_local = "localhost" in ai.base_url or "127.0.0.1" in ai.base_url
    if not ai.api_key and not is_local:
        raise LLMUnavailable("no AI API key configured")

    body = json.dumps(
        {
            "model": ai.model,
            "temperature": 0.4,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
    ).encode()
    req = urllib.request.Request(
        ai.base_url.rstrip("/") + "/chat/completions",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {ai.api_key or 'local'}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read())
        text = data["choices"][0]["message"]["content"]
    except Exception as exc:  # network, auth, bad response
        raise LLMUnavailable(str(exc)) from exc
    return extract_json(text)


def extract_json(text: str) -> object:
    """Pull the first JSON object/array out of a model reply (handles ```json fences)."""
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"(\{.*\}|\[.*\])", text, flags=re.DOTALL)
        if not match:
            raise LLMUnavailable("model reply had no JSON") from None
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError as exc:
            raise LLMUnavailable("model reply had invalid JSON") from exc
