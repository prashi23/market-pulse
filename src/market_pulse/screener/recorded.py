"""Demo-mode translator: serves pre-recorded specs instead of calling Claude.

Lets the screener run with no API key (for screenshots and recorded demos). It has the same
interface as `Translator`, and its specs go through the same QuerySpec validation and compiler.
"""

from __future__ import annotations

import json
from pathlib import Path

from .cache import normalise
from .spec import QuerySpec
from .translator import TranslationError

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PATH = REPO_ROOT / "demo" / "recorded_specs.json"

UNKNOWN_QUESTION = (
    "Demo mode only knows the sample questions; set ANTHROPIC_API_KEY and run without MP_DEMO "
    "for any question."
)


class RecordedTranslator:
    def __init__(self, path: str | Path = DEFAULT_PATH):
        raw = json.loads(Path(path).read_text())["specs"]
        self.specs = {normalise(q): QuerySpec.model_validate(s) for q, s in raw.items()}

    def translate(self, question: str) -> QuerySpec:
        spec = self.specs.get(normalise(question))
        if spec is None:
            raise TranslationError(UNKNOWN_QUESTION)
        return spec.model_copy(deep=True)
