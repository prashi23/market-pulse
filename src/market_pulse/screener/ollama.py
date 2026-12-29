"""Translate questions with an open model served by Ollama, with no API key.

Set SCREENER_MODEL to "ollama/<name>", e.g. "ollama/qwen3.5:9b". This client accepts the same
call the translator makes to Claude and returns the same shape. Ollama constrains the output
to the same JSON schema; effort, prompt caching and server-side fallbacks have no equivalent
and are ignored.
"""

from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass
from typing import Any

PREFIX = "ollama/"


@dataclass
class TextBlock:
    text: str
    type: str = "text"


@dataclass
class Response:
    content: list[TextBlock]
    stop_reason: str


class OllamaClient:
    """Exposes `client.beta.messages.create(...)`, the one call the translator makes."""

    def __init__(self, host: str | None = None):
        self.host = host or os.getenv("OLLAMA_HOST") or "http://127.0.0.1:11434"
        self.beta = self
        self.messages = self

    def create(self, *, model: str, max_tokens: int, system: list[dict[str, Any]],
               messages: list[dict[str, Any]], output_config: dict[str, Any], **_: Any) -> Response:
        body = self._post({
            "model": model.removeprefix(PREFIX),
            "messages": [{"role": "system", "content": "\n".join(b["text"] for b in system)}, *messages],
            "format": output_config["format"]["schema"],
            "stream": False,
            "think": False,
            "options": {"temperature": 0, "seed": 1, "num_ctx": 8192, "num_predict": max_tokens},
        })
        stop = "max_tokens" if body.get("done_reason") == "length" else "end_turn"
        return Response([TextBlock(body["message"]["content"])], stop)

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(f"{self.host}/api/chat", data=json.dumps(payload).encode(),
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=900) as reply:
            return json.load(reply)


def client_for(model: str) -> Any:
    """Ollama for "ollama/..." models, otherwise the Claude API."""
    if model.startswith(PREFIX):
        return OllamaClient()
    import anthropic

    return anthropic.Anthropic()
