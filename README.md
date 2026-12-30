# market-pulse

A **real-time market-data pipeline** with a **natural-language stock screener** on top.

Ask *"large-cap tech, P/E under 20, up 5% this week"* and get a table back, computed from a live stream.

```
 price feed ──► Kafka ──► Flink SQL (1-min OHLCV, event-time windows) ──► Iceberg on S3 (SeaweedFS)
     │            │                                                          │
     │            └──► cache-writer ──► Valkey (latest price, cached specs)   │
     │                                         │                             │
     ▼                                         ▼                             ▼
                      screener API:  question ──► Claude ──► JSON spec ──► our compiler ──► SQL ──► DuckDB
```

## Why it's built this way

**The model never writes SQL.** Claude fills in a small JSON *query spec* (fields, operators, values, sort, limit), constrained by a strict schema. Our own compiler turns the spec into **parameterised** SQL over one read-only view, using column names from an allowlist. So:

- SQL injection is impossible by construction. Values are always bound parameters, and identifiers only ever come from the allowlist ([tests](tests/test_spec_and_compiler.py)).
- No runaway queries: the row limit is capped and there are no joins or subqueries to generate.
- Every answer is explainable. The API returns the spec, the SQL and the model's one-line explanation alongside the rows.
- Questions the data can't answer (news, forecasts, "what should I buy") are refused, not invented.

**The cache stores translations, not results.** The paid, slow step (question → spec) is cached in Valkey, keyed by the normalised question and the prompt version. Results are always recomputed, so a cached screen still shows recent prices.

**Screens are answered from memory.** A background thread copies the screener's data into a small in-memory table every 10 seconds, reading only new bars from Iceberg. Screens do not wait for S3 or for each other, and keep working on the last good data if the lake is down; `/healthz` reports how old that data is. On the full stack with 8 hours of bars, this met the target (p95 within 500 ms) at up to 480 requests/s; the version before it missed at 1. [Results and limits](docs/load-test.md).

**Streaming is event-time.** Flink assigns ticks to 1-minute windows by trade time, with a watermark for late data, and writes OHLCV bars to an Apache Iceberg table. DuckDB reads Iceberg directly, so the same table serves the screener, notebooks, or Spark later.

| Component | Tech |
|---|---|
| Ingest | Kafka 3.9 (KRaft, no ZooKeeper), idempotent producer |
| Stream processing | Flink 1.20 SQL, tumbling event-time windows |
| Lakehouse | Apache Iceberg (REST catalog) on SeaweedFS (S3 API) |
| Hot cache | Valkey 8 |
| Query | DuckDB |
| AI | Claude (`claude-opus-5-5`) with structured outputs, prompt caching, refusal fallbacks; or an open model through Ollama |

## Quick start

```bash
make demo                          # screener UI on localhost:8000: seeded data, recorded translations, no Docker or API key
make test                          # unit tests, no Docker or API key needed
export ANTHROPIC_API_KEY=...
make up                            # Kafka, Flink, Iceberg, SeaweedFS, Valkey, feed, screener
make screen Q="large-cap tech, P/E under 20, up 5% this week"
make loadtest                      # find the traffic a running screener can take
make evals                         # score the translator on evals/questions.json
make static-demo                   # server-free copy of the UI in dist/static-demo (sample questions only)
```

![Screener](docs/screenshot.png)

**Does it run?** Yes: see [a real run](docs/proof-run.md), or start the `pipeline` workflow yourself. With an open model (Qwen 3.5 9b), the translator got 7 of 8 eval questions right; [scores and misses](docs/proof-run.md#the-translator-with-a-real-model) are in the same file.

To run the evals on an open model instead of Claude, set `SCREENER_MODEL=ollama/<name>`, and `OLLAMA_HOST` if [Ollama](https://ollama.com) is not on `127.0.0.1:11434`. No API key is needed. `docker-compose.yml` does not pass these settings on, so `make up` still uses Claude.

## Data

Companies are **fictional** (Novatek, Qubitline, ...) with made-up fundamentals, and prices come from a simulator (geometric Brownian motion with occasional news jumps). That keeps the demo free and avoids anyone mistaking it for real data. To use real data, replace `feed.py` with a websocket client for your market-data provider and load real fundamentals into `fundamentals.parquet`.

**Not investment advice.** The screener filters data; it does not recommend anything.

## Roadmap

- [ ] Real feed adapter (websocket) behind the same `Tick` interface
- [ ] Iceberg compaction + snapshot expiry job
- [ ] Semantic cache (embedding similarity) for paraphrased questions
- [ ] Grafana dashboard: consumer lag, Flink checkpoint duration, screener p95
- [ ] Kubernetes deploy (Strimzi + Flink operator)

## License

MIT
