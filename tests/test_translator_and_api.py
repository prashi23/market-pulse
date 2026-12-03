from conftest import FakeClient, FakeValkey, Response
from fastapi.testclient import TestClient
from test_spec_and_compiler import LARGE_CAP_TECH

from market_pulse.cache_writer import apply_tick
from market_pulse.feed import Simulator
from market_pulse.screener.api import create_app
from market_pulse.screener.cache import SpecCache
from market_pulse.screener.translator import SYSTEM_PROMPT, Translator


def make(outputs, con, valkey=None):
    client = FakeClient(outputs)
    valkey = valkey or FakeValkey()
    app = create_app(Translator(client), con, SpecCache(valkey), valkey)
    return client, TestClient(app), valkey


def test_screen_end_to_end_and_cache(con):
    client, http, _ = make([LARGE_CAP_TECH], con)
    q = {"question": "Large-cap tech, P/E under 20, up 5% this week?"}

    first = http.post("/screen", json=q)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["cached"] is False
    assert all(r["sector"] == "Technology" for r in body["rows"])
    assert "disclaimer" in body

    # Same question, different spacing and case: served from cache, no second model call.
    second = http.post("/screen", json={"question": "  large-cap TECH, p/e under 20, up 5% this week "})
    assert second.json()["cached"] is True
    assert len(client.messages.calls) == 1


def test_request_shape(con):
    client, http, _ = make([LARGE_CAP_TECH], con)
    http.post("/screen", json={"question": "large cap tech"})
    call = client.messages.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["system"][0]["text"] == SYSTEM_PROMPT
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert call["fallbacks"] == "default"
    assert "<question>large cap tech</question>" in call["messages"][0]["content"]


def test_unsupported_question_is_422_and_not_cached(con):
    unsupported = {"filters": [], "sort": None, "limit": 20, "explanation": "",
                   "unsupported_reason": "I can't predict prices or give investment advice."}
    client, http, valkey = make([unsupported, unsupported], con)
    r = http.post("/screen", json={"question": "which stock will double next year?"})
    assert r.status_code == 422
    assert "advice" in r.json()["detail"]
    assert valkey.store == {}


def test_invalid_model_output_is_422(con):
    crypto = {"field": "sector", "op": "=", "number": None, "text": ["Crypto"]}
    bad = LARGE_CAP_TECH | {"filters": [crypto]}
    _, http, _ = make([bad], con)
    r = http.post("/screen", json={"question": "crypto stocks"})
    assert r.status_code == 422
    assert "invalid" in r.json()["detail"]


def test_refusal_is_422(con):
    _, http, _ = make([Response([], stop_reason="refusal")], con)
    assert http.post("/screen", json={"question": "something"}).status_code == 422


def test_live_price_from_valkey(con):
    valkey = FakeValkey()
    for tick in Simulator(seed=1).step(1.0, now_ms=1_700_000_000_000):
        apply_tick(valkey, tick.to_json())
    _, http, _ = make([], con, valkey)
    r = http.get("/price/nova")
    assert r.status_code == 200
    assert r.json()["symbol"] == "NOVA"
    assert r.json()["price"] > 0


def test_simulator_is_deterministic_with_seed():
    a = [t.price for t in Simulator(seed=42).step(1.0, 0)]
    b = [t.price for t in Simulator(seed=42).step(1.0, 0)]
    assert a == b and all(p > 0 for p in a)
