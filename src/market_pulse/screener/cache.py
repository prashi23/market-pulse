"""Cache translated specs in Valkey.

Only the question -> spec translation is cached (that is the slow, paid step). Results are
always computed again, so cached screens still show current prices.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from .spec import QuerySpec

PROMPT_VERSION = "v1"  # bump when the system prompt changes, so old specs are not reused


def normalise(question: str) -> str:
    return re.sub(r"\s+", " ", question.strip().lower()).rstrip("?.! ")


class SpecCache:
    def __init__(self, client: Any | None, ttl_s: int = 24 * 3600):
        self.client = client
        self.ttl_s = ttl_s

    def key(self, question: str) -> str:
        digest = hashlib.sha256(normalise(question).encode()).hexdigest()[:32]
        return f"spec:{PROMPT_VERSION}:{digest}"

    def get(self, question: str) -> QuerySpec | None:
        if self.client is None:
            return None
        try:
            raw = self.client.get(self.key(question))
        except Exception:
            return None  # cache is an optimisation; never fail a request because of it
        return QuerySpec.model_validate_json(raw) if raw else None

    def set(self, question: str, spec: QuerySpec) -> None:
        if self.client is None or spec.unsupported_reason:
            return
        try:
            self.client.setex(self.key(question), self.ttl_s, spec.model_dump_json())
        except Exception:
            pass
