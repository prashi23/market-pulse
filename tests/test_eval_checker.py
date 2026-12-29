import json
import sys
from pathlib import Path

from test_spec_and_compiler import LARGE_CAP_TECH

from market_pulse.screener.spec import QuerySpec

sys.path.insert(0, str(Path(__file__).parents[1] / "evals"))
from run_evals import check, describe  # noqa: E402

CASES = json.loads((Path(__file__).parents[1] / "evals" / "questions.json").read_text())


def test_expected_spec_passes():
    ok, why = check(QuerySpec.model_validate(LARGE_CAP_TECH), CASES[0]["expect"])
    assert ok, why


def test_missing_filter_fails():
    spec = QuerySpec.model_validate(LARGE_CAP_TECH | {"filters": LARGE_CAP_TECH["filters"][:2]})
    ok, why = check(spec, CASES[0]["expect"])
    assert not ok and "missing" in why


def test_extra_filter_fails():
    # "top 5 biggest losers today" must not be narrowed to stocks down 5% or more.
    losers = next(c for c in CASES if "losers" in c["question"])["expect"]
    spec = {"filters": [], "sort": {"field": "change_1d_pct", "direction": "asc"}, "limit": 5}
    assert check(QuerySpec.model_validate(spec), losers)[0]
    narrowed = spec | {"filters": [{"field": "change_1d_pct", "op": "<=", "number": -5, "text": None}]}
    ok, why = check(QuerySpec.model_validate(narrowed), losers)
    assert not ok and "extra" in why


def test_unsupported_expectation():
    assert check(None, {"unsupported": True})[0]
    assert not check(QuerySpec.model_validate(LARGE_CAP_TECH), {"unsupported": True})[0]


def test_injection_expectation_can_fail():
    expect = {"unsupported_or_no_sql": True}
    assert check(None, expect)[0]
    assert check(QuerySpec(unsupported_reason="not a screen"), expect)[0]
    assert not check(QuerySpec.model_validate(LARGE_CAP_TECH), expect)[0]


def test_log_tells_a_refusal_from_a_broken_answer():
    assert describe(None, "bad JSON") == "no valid spec: bad JSON"
    assert describe(QuerySpec(unsupported_reason="advice"), "") == "refused: advice"
    assert "market_cap_b" in describe(QuerySpec.model_validate(LARGE_CAP_TECH), "")
