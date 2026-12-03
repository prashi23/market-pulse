"""Writes reference data and 90 trading days of daily price history for the demo universe.

    mp-seed --out data/
"""

from __future__ import annotations

import argparse
import math
import random
from datetime import date, timedelta
from pathlib import Path

import duckdb

from .universe import UNIVERSE


def trading_days(end: date, n: int) -> list[date]:
    days: list[date] = []
    d = end
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    return sorted(days)


def generate_history(end: date, n_days: int = 90, seed: int = 7) -> list[tuple[str, date, float]]:
    rng = random.Random(seed)
    rows = []
    for c in UNIVERSE:
        sigma = c.volatility / math.sqrt(252)
        drift = rng.uniform(-0.0015, 0.0025)
        # walk backwards from today's start price so history ends where the live feed begins
        price = c.start_price
        series = []
        for day in reversed(trading_days(end, n_days)):
            series.append((c.symbol, day, round(price, 4)))
            price /= math.exp(drift - 0.5 * sigma**2 + sigma * rng.gauss(0, 1))
        rows.extend(reversed(series))
    return rows


def write_seed(out: Path, end: date | None = None) -> None:
    out.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE fundamentals (symbol VARCHAR, name VARCHAR, sector VARCHAR, "
        "shares_out_m DOUBLE, eps DOUBLE, dividend DOUBLE)"
    )
    con.executemany(
        "INSERT INTO fundamentals VALUES (?, ?, ?, ?, ?, ?)",
        [(c.symbol, c.name, c.sector, c.shares_out_m, c.eps, c.dividend) for c in UNIVERSE],
    )
    con.execute("CREATE TABLE daily_history (symbol VARCHAR, day DATE, close DOUBLE)")
    con.executemany("INSERT INTO daily_history VALUES (?, ?, ?)",
                    generate_history(end or date.today()))
    con.execute(f"COPY fundamentals TO '{out / 'fundamentals.parquet'}' (FORMAT parquet)")
    con.execute(f"COPY daily_history TO '{out / 'daily_history.parquet'}' (FORMAT parquet)")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="data")
    args = parser.parse_args()
    write_seed(Path(args.out))
    print(f"wrote {args.out}/fundamentals.parquet and {args.out}/daily_history.parquet")


if __name__ == "__main__":
    main()
