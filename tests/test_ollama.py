import json

import pytest
from test_spec_and_compiler import LARGE_CAP_TECH

from market_pulse.screener.ollama import OllamaClient
from market_pulse.screener.spec import QuerySpec, json_schema
from market_pulse.screener.translator import SYSTEM_PROMPT, TranslationError, Translator


def make(monkeypatch, content, done_reason="stop"):
    client, sent = OllamaClient(), []

    def post(payload):
        sent.append(payload)
        return {"message": {"content": content}, "done_reason": done_reason}

    monkeypatch.setattr(client, "_post", post)
    return sent, Translator(client, model="ollama/qwen3.5:9b")


def test_translator_runs_unchanged_on_an_open_model(monkeypatch):
    sent, translator = make(monkeypatch, json.dumps(LARGE_CAP_TECH))
    assert translator.translate("large cap tech") == QuerySpec.model_validate(LARGE_CAP_TECH)
    assert sent[0]["model"] == "qwen3.5:9b"
    assert sent[0]["format"] == json_schema()
    assert sent[0]["messages"][0] == {"role": "system", "content": SYSTEM_PROMPT}
    assert "<question>large cap tech</question>" in sent[0]["messages"][1]["content"]


def test_our_validator_still_rejects_a_bad_spec(monkeypatch):
    crypto = {"field": "sector", "op": "=", "number": None, "text": ["Crypto"]}
    _, translator = make(monkeypatch, json.dumps(LARGE_CAP_TECH | {"filters": [crypto]}))
    with pytest.raises(TranslationError, match="invalid"):
        translator.translate("crypto stocks")


def test_truncated_output_is_an_error(monkeypatch):
    _, translator = make(monkeypatch, "{", done_reason="length")
    with pytest.raises(TranslationError, match="ran out"):
        translator.translate("anything")
