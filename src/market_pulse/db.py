"""DuckDB query layer: one read-only `screener` view over history, live bars and fundamentals."""

from __future__ import annotations

import os
from pathlib import Path

import duckdb

SCREENER_VIEW = """
CREATE OR REPLACE VIEW screener AS
WITH ranked AS (
    SELECT symbol, day, close,
           row_number() OVER (PARTITION BY symbol ORDER BY day DESC) AS rn
    FROM daily
),
closes AS (
    SELECT symbol,
           max(close) FILTER (WHERE rn = 1)  AS price,
           max(close) FILTER (WHERE rn = 2)  AS close_1d,
           max(close) FILTER (WHERE rn = 6)  AS close_5d,
           max(close) FILTER (WHERE rn = 22) AS close_30d
    FROM ranked GROUP BY symbol
)
SELECT f.symbol,
       f.name,
       f.sector,
       round(p.price, 2)                                         AS price,
       round(p.price * f.shares_out_m / 1000, 2)                 AS market_cap_b,
       CASE WHEN f.eps > 0 THEN round(p.price / f.eps, 2) END    AS pe_ratio,
       round(f.dividend / p.price * 100, 2)                      AS dividend_yield_pct,
       round((p.price / p.close_1d - 1) * 100, 2)                AS change_1d_pct,
       round((p.price / p.close_5d - 1) * 100, 2)                AS change_5d_pct,
       round((p.price / p.close_30d - 1) * 100, 2)               AS change_30d_pct
FROM fundamentals f JOIN closes p USING (symbol)
"""


def connect(data_dir: str | Path, iceberg: dict[str, str] | None = None) -> duckdb.DuckDBPyConnection:
    """Open DuckDB with the screener view.

    History and fundamentals come from parquet files. If `iceberg` is given (REST catalog
    endpoint + S3 settings), today's closes come from the live `market.bars_1m` table that
    Flink writes, so screens reflect the stream. Call `load_new_bars` to pick up later ones.
    """
    data_dir = Path(data_dir)
    con = duckdb.connect()
    for view, file in (("fundamentals", "fundamentals.parquet"), ("history", "daily_history.parquet")):
        con.execute(f"CREATE VIEW {view} AS SELECT * FROM read_parquet('{data_dir / file}')")
    if iceberg:
        _attach_iceberg(con, iceberg)
        con.execute("CREATE TABLE live (symbol VARCHAR, day DATE, close DOUBLE, bar_at TIMESTAMP, "
                    "PRIMARY KEY (symbol, day))")
        load_new_bars(con)
        con.execute("""
            CREATE VIEW daily AS
            SELECT * FROM history WHERE (symbol, day) NOT IN (SELECT symbol, day FROM live)
            UNION ALL SELECT symbol, day, close FROM live
        """)
    else:
        con.execute("CREATE VIEW daily AS SELECT * FROM history")
    con.execute(SCREENER_VIEW)
    return con


def load_new_bars(con: duckdb.DuckDBPyConnection) -> None:
    """Bring `live` (each day's latest close) up to date, reading only bars since the last call.

    The overlap covers bars of one minute that reach the table in different commits. Iceberg keeps
    each file's time range, so older files are skipped and the cost does not grow with the table.
    """
    if not con.execute("SELECT count(*) FROM duckdb_tables() WHERE table_name = 'live'").fetchone()[0]:
        return   # no live table: history only
    since = con.execute("SELECT max(bar_at) - INTERVAL 10 MINUTE FROM live").fetchone()[0]
    con.execute(f"""
        INSERT INTO live
        SELECT symbol, CAST(window_start AS DATE), arg_max(close, window_start), max(window_start)
        FROM lake.market.bars_1m {"WHERE window_start >= ?" if since else ""}
        GROUP BY ALL
        ON CONFLICT (symbol, day) DO UPDATE SET close = excluded.close, bar_at = excluded.bar_at
        WHERE excluded.bar_at >= live.bar_at
    """, [since] if since else [])


def _attach_iceberg(con: duckdb.DuckDBPyConnection, cfg: dict[str, str]) -> None:
    con.execute("INSTALL iceberg; LOAD iceberg; INSTALL httpfs; LOAD httpfs;")
    con.execute(
        "CREATE SECRET s3 (TYPE s3, KEY_ID ?, SECRET ?, ENDPOINT ?, URL_STYLE 'path', USE_SSL false)",
        [cfg["s3_key"], cfg["s3_secret"], cfg["s3_endpoint"]],
    )
    con.execute(
        f"ATTACH 'warehouse' AS lake (TYPE iceberg, ENDPOINT '{cfg['catalog_uri']}', "
        "AUTHORIZATION_TYPE 'none')"
    )


def iceberg_from_env() -> dict[str, str] | None:
    uri = os.getenv("ICEBERG_CATALOG_URI")
    if not uri:
        return None
    return {
        "catalog_uri": uri,
        "s3_endpoint": os.getenv("S3_ENDPOINT", "s3:9000"),
        "s3_key": os.getenv("S3_ACCESS_KEY", "admin"),
        "s3_secret": os.getenv("S3_SECRET_KEY", "password"),
    }
