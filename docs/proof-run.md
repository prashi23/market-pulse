# A real run

Output of [`scripts/pipeline_check.py`](../scripts/pipeline_check.py) against the full Docker Compose stack, from [this GitHub Actions run](https://github.com/prashi23/market-pulse/actions/runs/52547050835) on 2026-12-29. Prices are simulated; the pipeline is not.

```
Iceberg: 36 one-minute bars, 18 symbols, 2 windows, 3852 trades
Windows: 2026-12-29 15:00:00 to 2026-12-29 15:01:00
Valkey: latest price for 18 symbols

SELECT symbol, name, sector, price, market_cap_b, pe_ratio, dividend_yield_pct, change_1d_pct, change_5d_pct, change_30d_pct FROM screener ORDER BY change_1d_pct ASC NULLS LAST LIMIT 5
('GNOM', 'Genomark Bio', 'Healthcare', 22.41, 3.36, None, 0.0, -6.65, -18.39, -20.43)
('PTRO', 'Petrova Energy', 'Energy', 104.04, 322.51, 11.69, 3.46, -2.36, -1.58, 0.88)
('BKRV', 'Bankriver Group', 'Financials', 60.9, 176.61, 10.88, 3.94, -1.03, -3.99, -5.09)
('KSTR', 'Kestrel Power', 'Utilities', 31.03, 1.4, 16.33, 3.55, -1.03, -1.14, -3.12)
('CRTE', 'Crate & Cart', 'Consumer', 88.16, 114.6, 20.04, 1.59, -0.9, 1.25, 0.25)
```

What it shows: ticks went through Kafka, Flink committed 1-minute bars to Iceberg, and DuckDB ran a compiled screen over the live table. What it does not show: no model was called. The screen used a hand-written spec; model quality is measured by the `evals` workflow.
