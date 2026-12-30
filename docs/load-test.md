# Load test: screens from S3 against screens from memory

Before this change, every screen waited its turn for one DuckDB connection and reread the live Iceberg table. Now a background thread copies the data into memory every 10 seconds and screens read that copy.

Target: 95% of requests answered within 500 ms, and none failed. Measured on 30 December 2026 on the full stack (Kafka, Flink, Iceberg on SeaweedFS, Valkey) in one GitHub Actions run, with about 8 hours of one-minute bars in the table: [run 52772892479](https://github.com/prashi23/market-pulse/actions/runs/52772892479).

## Results

| | Before (`0987101`) | After (`dc86585`) |
|---|---|---|
| p95 at 1 request/s | 624 ms (target missed) | 5 ms |
| Highest rate tested that met the target | none | 480 requests/s |
| Object storage stopped | did not answer | answered 5 requests/s, p95 5 ms, none failed |

After the change, by rate:

| Requests/s | Answered/s | Failed | p50 | p95 | p99 | Target met |
|---|---|---|---|---|---|---|
| 1 | 1.0 | 0 | 4 ms | 5 ms | 5 ms | yes |
| 20 | 20.0 | 0 | 3 ms | 5 ms | 8 ms | yes |
| 160 | 160.0 | 0 | 2 ms | 3 ms | 4 ms | yes |
| 320 | 320.0 | 0 | 2 ms | 5 ms | 10 ms | yes |
| 480 | 479.9 | 0 | 2 ms | 4 ms | 11 ms | yes |
| 640 | 629.0 | 0 | 434 ms | 588 ms | 607 ms | **no** |

One screen at a time, as the table grew:

| Minutes of bars | Before | After | Age of data, after |
|---|---|---|---|
| 68 | 547 ms | 89 ms | 2.6 s |
| 162 | 634 ms | 7 ms | 5.3 s |
| 259 | 855 ms | 5 ms | 0.8 s |
| 357 | 878 ms | 4 ms | 6.6 s |
| 456 | 988 ms | 4 ms | 5.1 s |
| 488 | 739 ms | 6 ms | 3.5 s |

With storage stopped, `/healthz` reported `{"status":"stale","data_age_s":133.6}`.

## The trade-off

Prices in a screen can be about 10 seconds old. Bars only arrive once a minute, so little is lost. During an outage screens keep showing the last good data, however old: callers that care should check `/healthz`.

## What this does not show

- It is one run on one shared machine. The load generator ran on that machine too, so the service's own limit may be higher than 480.
- Each rate ran for 8 seconds. The "before" test stopped at its first step, 8 requests. The one-at-a-time timings above agree with it.
- The bars were replayed at 60x speed with 1 s checkpoints, to build up many small files quickly. A table written in real time may have a different file layout.
- Translations were cached, so no model was called. A new question also waits for the model.

## Run it again

Start the `loadtest` workflow, or run `make loadtest-stack` (needs Docker).
