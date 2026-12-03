import json
import sys
from pathlib import Path

import pytest
from conftest import FakeValkey
from fastapi.testclient import TestClient

from market_pulse.cache_writer import apply_tick
from market_pulse.feed import Simulator
from market_pulse.screener.api import create_app, load_examples
from market_pulse.screener.cache import SpecCache, normalise
from market_pulse.screener.compiler import compile_spec
from market_pulse.screener.prices import SimulatedPrices
from market_pulse.screener.recorded import RecordedTranslator
from market_pulse.screener.translator import TranslationError
from market_pulse.universe import UNIVERSE

sys.path.insert(0, str(Path(__file__).parents[1] / "evals"))
from run_evals import check  # noqa: E402

CASES = json.loads((Path(__file__).parents[1] / "evals" / "questions.json").read_text())


@pytest.fixture
def demo(con):
    prices = SimulatedPrices(interval_s=0.05, seed=3)
    app = create_app(RecordedTranslator(), con, SpecCache(None), demo=True, live_prices=prices)
    yield TestClient(app), prices
    prices.stop()


@pytest.mark.parametrize("case", CASES, ids=[c["question"][:30] for c in CASES])
def test_recorded_spec_for_every_eval_question(case, con):
    spec = RecordedTranslator().translate(case["question"])
    ok, why = check(spec, case["expect"])
    assert ok, why
    if not spec.unsupported_reason:
        sql, params = compile_spec(spec)
        con.execute(sql, params).fetchall()  # compiles and runs against the seeded view


def test_recorded_lookup_is_normalised():
    t = RecordedTranslator()
    assert t.translate("  TOP 5 biggest losers   today? ").limit == 5


def test_recorded_unknown_question():
    with pytest.raises(TranslationError, match="Demo mode only knows the sample questions"):
        RecordedTranslator().translate("mid caps with rising dividends")


def test_demo_screen_and_refusals(demo):
    http, _ = demo
    for case in CASES:
        r = http.post("/screen", json={"question": case["question"]})
        if "filters" in case["expect"]:
            assert r.status_code == 200, r.text
            assert r.json()["cached"] is False
        else:
            assert r.status_code == 422  # refused: no SQL compiled, nothing executed
            assert r.json()["detail"]
    r = http.post("/screen", json={"question": "mid caps with rising dividends"})
    assert r.status_code == 422 and "ANTHROPIC_API_KEY" in r.json()["detail"]


def test_meta_demo_and_live(demo, con):
    http, _ = demo
    m = http.get("/meta").json()
    assert m["mode"] == "demo" and m["translator"] == "recorded" and m["prices"] == "simulator"
    assert [e["question"] for e in m["examples"]] == [c["question"] for c in CASES]
    assert sum(e["refusal"] for e in m["examples"]) == 3

    live = TestClient(create_app(RecordedTranslator(), con, SpecCache(None))).get("/meta").json()
    assert live["mode"] == "live" and live["prices"] is None


def test_prices_demo_mode(demo):
    http, prices = demo
    r = http.get("/prices")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "simulator"
    assert set(body["prices"]) == {c.symbol for c in UNIVERSE}
    assert all(p["price"] > 0 and p["ts_ms"] > 0 for p in body["prices"].values())

    first = body["prices"]["NOVA"]["ts_ms"]
    prices.start()
    prices._stop.wait(0.3)
    assert http.get("/prices").json()["prices"]["NOVA"]["ts_ms"] > first


def test_prices_from_valkey(con):
    valkey = FakeValkey()
    for tick in Simulator(seed=1).step(1.0, now_ms=1_700_000_000_000):
        apply_tick(valkey, tick.to_json())
    http = TestClient(create_app(RecordedTranslator(), con, SpecCache(valkey), valkey))
    body = http.get("/prices").json()
    assert body["source"] == "valkey" and len(body["prices"]) == len(UNIVERSE)


def test_prices_unconfigured_is_503(con):
    http = TestClient(create_app(RecordedTranslator(), con, SpecCache(None)))
    assert http.get("/prices").status_code == 503


def test_index_serves_page(demo):
    http, _ = demo
    r = http.get("/")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert "How this answer was made" in r.text
    for asset in ("static/app.css", "static/app.js"):
        assert f'"{asset}"' in r.text
        assert http.get("/" + asset).status_code == 200


def test_page_makes_no_external_requests():
    static = Path(__file__).parents[1] / "src" / "market_pulse" / "screener" / "static"
    for f in static.iterdir():
        text = f.read_text()
        assert "http://" not in text and "https://" not in text, f.name


def test_load_examples_missing_file(tmp_path):
    assert load_examples(tmp_path / "nope.json") == []


def test_page_uses_relative_paths_only():
    # so the page and the static export both work under a subpath like /portfolio/demos/market-pulse/
    static = Path(__file__).parents[1] / "src" / "market_pulse" / "screener" / "static"
    html = (static / "index.html").read_text()
    assert 'href="/' not in html and 'src="/' not in html
    js = (static / "app.js").read_text()
    for absolute in ('"/meta', '"/screen', '"/prices', '"/static', '"/data'):
        assert absolute not in js


def test_static_demo_export(tmp_path):
    from market_pulse.static_demo import export

    out = tmp_path / "site"
    stats = export(out, readme_url="https://example.invalid/market-pulse#readme")
    assert stats == {"screens": len(CASES), "symbols": len(UNIVERSE)}

    page = (out / "index.html").read_text()
    assert 'data-mode="static"' in page and "Content-Security-Policy" in page
    assert (out / "static" / "app.js").exists() and (out / "static" / "app.css").exists()

    meta = json.loads((out / "data" / "meta.json").read_text())
    assert meta["mode"] == "static" and meta["readme_url"].endswith("#readme")

    screens = json.loads((out / "data" / "screens.json").read_text())
    for case in CASES:
        rec = screens[normalise(case["question"])]
        if "filters" in case["expect"]:
            assert rec["status"] == 200
            body = rec["body"]
            assert body["sql"].startswith("SELECT ") and body["sql"].count("?") == len(body["params"])
        else:
            assert rec["status"] == 422 and rec["body"]["detail"]

    prices = json.loads((out / "data" / "prices.json").read_text())
    assert set(prices["prices"]) == {c.symbol for c in UNIVERSE}
