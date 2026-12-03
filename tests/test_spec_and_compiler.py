import pytest
from pydantic import ValidationError

from market_pulse.screener.compiler import compile_spec
from market_pulse.screener.spec import FIELDS, QuerySpec

LARGE_CAP_TECH = {
    "filters": [
        {"field": "sector", "op": "=", "number": None, "text": ["Technology"]},
        {"field": "market_cap_b", "op": ">=", "number": 10, "text": None},
        {"field": "pe_ratio", "op": "<", "number": 20, "text": None},
        {"field": "change_5d_pct", "op": ">=", "number": 5, "text": None},
    ],
    "sort": {"field": "change_5d_pct", "direction": "desc"},
    "limit": 20,
    "explanation": "Large-cap tech stocks with P/E under 20, up at least 5% this week.",
    "unsupported_reason": None,
}


def test_compiles_to_parameterised_sql():
    sql, params = compile_spec(QuerySpec.model_validate(LARGE_CAP_TECH))
    assert sql == (
        f"SELECT {', '.join(FIELDS)} FROM screener WHERE lower(sector) = lower(?) "
        "AND market_cap_b >= ? AND pe_ratio < ? AND change_5d_pct >= ? "
        "ORDER BY change_5d_pct DESC NULLS LAST LIMIT 20"
    )
    assert params == ["Technology", 10, 20, 5]


def test_values_never_reach_sql_text():
    evil = "Technology'; DROP TABLE fundamentals; --"
    spec = QuerySpec(filters=[{"field": "name", "op": "=", "text": [evil]}])
    sql, params = compile_spec(spec)
    assert "DROP" not in sql
    assert params == [evil]


@pytest.mark.parametrize("bad", [
    {"field": "password", "op": "=", "text": ["x"]},                 # unknown column
    {"field": "price", "op": "in", "number": 5},                      # text op on number
    {"field": "price", "op": ">", "text": ["5"]},                     # missing number
    {"field": "sector", "op": ">", "text": ["Technology"]},           # number op on text
    {"field": "sector", "op": "=", "text": ["Crypto"]},               # unknown sector
    {"field": "symbol", "op": "=", "text": ["A", "B"]},               # = takes one value
    {"field": "price; DROP TABLE x", "op": ">", "number": 1},         # injected identifier
])
def test_rejects_invalid_filters(bad):
    with pytest.raises(ValidationError):
        QuerySpec(filters=[bad])


def test_limit_is_bounded():
    with pytest.raises(ValidationError):
        QuerySpec(limit=10_000)


def test_runs_against_seeded_data(con):
    spec = QuerySpec.model_validate(LARGE_CAP_TECH | {"filters": LARGE_CAP_TECH["filters"][:2]})
    sql, params = compile_spec(spec)
    rows = con.execute(sql, params).fetchall()
    assert rows, "expected large-cap tech companies in the demo universe"
    cols = list(FIELDS)
    for row in rows:
        r = dict(zip(cols, row, strict=True))
        assert r["sector"] == "Technology"
        assert r["market_cap_b"] >= 10


def test_screener_view_columns(con):
    row = con.execute("SELECT * FROM screener WHERE symbol = 'QBIT'").fetchone()
    cols = [d[0] for d in con.description]
    r = dict(zip(cols, row, strict=True))
    assert r["pe_ratio"] is None  # negative earnings -> no P/E
    assert r["price"] == 41.5     # history ends at the feed's start price
