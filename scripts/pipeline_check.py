"""Check the running stack end to end. Run inside the screener container:

    docker compose exec -T screener python - < scripts/pipeline_check.py

Exits non-zero until Flink has committed at least two windows to Iceberg.
"""

import os

import redis

from market_pulse import db
from market_pulse.screener.compiler import compile_spec
from market_pulse.screener.spec import QuerySpec

con = db.connect(os.environ["DATA_DIR"], db.iceberg_from_env())
bars, symbols, windows, trades, first, last = con.execute(
    "SELECT count(*), count(DISTINCT symbol), count(DISTINCT window_start), sum(trades), "
    "min(window_start), max(window_start) FROM lake.market.bars_1m"
).fetchone()
assert windows >= 2, f"only {windows} window(s) so far"
bad = con.execute(
    "SELECT count(*) FROM lake.market.bars_1m "
    'WHERE low > least("open", "close") OR high < greatest("open", "close")'
).fetchone()[0]
assert bad == 0, f"{bad} inconsistent bars"
latest = redis.Redis.from_url(os.environ["VALKEY_URL"]).hlen("latest")
assert latest == symbols, f"{latest} live prices for {symbols} symbols"

print(f"Iceberg: {bars} one-minute bars, {symbols} symbols, {windows} windows, {trades} trades")
print(f"Windows: {first} to {last}")
print(f"Valkey: latest price for {latest} symbols")

# A hand-written spec (no model), compiled by the real compiler and run over the live table.
spec = QuerySpec.model_validate({"filters": [], "limit": 5,
                                 "sort": {"field": "change_1d_pct", "direction": "asc"}})
sql, params = compile_spec(spec)
print(f"\n{sql}")
rows = con.execute(sql, params).fetchall()
assert len(rows) == 5
for row in rows:
    print(row)
