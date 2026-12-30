#!/usr/bin/env python3
"""Find the traffic at which the screener stops meeting its target.

    make demo                 # in one terminal
    make loadtest             # in another

Sends sample questions at a fixed rate, one step at a time, and stops at the first step that misses:
95% of requests within 500 ms, and none failed. Latency counts from when a request was due, not from when
it was sent, so a server that falls behind cannot hide it. Standard library only.
"""

from __future__ import annotations

import argparse
import http.client
import json
import math
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

P95_TARGET_MS = 500
TIMEOUT_S = 10
WORKERS = 256
IDLE_S = 3   # the server closes connections that sit idle for 5 s, so do not reuse those
QUESTIONS = (
    "large-cap tech, P/E under 20, up 5% this week",
    "healthcare stocks yielding more than 2%",
    "top 5 biggest losers today",
    "small caps in energy or utilities",
    "cheap profitable industrials",
)
_local = threading.local()


def percentile(values: list[float], q: float) -> float:
    """Nearest rank: the smallest value that at least q of all values do not exceed."""
    return sorted(values)[max(0, math.ceil(q * len(values)) - 1)]


def post(host: str, port: int, question: str) -> bool:
    """True if the screener answered 200. Reuses one connection per worker, as a browser would."""
    conn = getattr(_local, "conn", None)
    if conn is None or time.monotonic() - _local.used > IDLE_S:
        conn = _local.conn = http.client.HTTPConnection(host, port, timeout=TIMEOUT_S)
    try:
        conn.request("POST", "/screen", json.dumps({"question": question}),
                     {"content-type": "application/json"})
        response = conn.getresponse()
        response.read()
        _local.used = time.monotonic()
        return response.status == 200
    except (OSError, http.client.HTTPException):
        conn.close()
        _local.conn = None
        return False


def step(pool: ThreadPoolExecutor, host: str, port: int, rps: int, seconds: float) -> dict:
    """Send rps requests a second for the given time and report what callers saw."""
    results: list[tuple[float, bool]] = []
    start = time.perf_counter() + 0.05

    def one(due: float, question: str) -> None:
        ok = post(host, port, question)
        results.append(((time.perf_counter() - due) * 1000, ok))   # list.append is thread-safe

    futures = []
    for i in range(int(rps * seconds)):
        due = start + i / rps
        time.sleep(max(0.0, due - time.perf_counter()))
        futures.append(pool.submit(one, due, QUESTIONS[i % len(QUESTIONS)]))
    for future in futures:
        future.result()
    elapsed = time.perf_counter() - start
    latencies = [ms for ms, _ in results]
    row = {"rps": rps, "requests": len(results), "failed": sum(not ok for _, ok in results),
           "answered_rps": round(sum(ok for _, ok in results) / max(elapsed, seconds), 1),
           **{f"p{q}_ms": round(percentile(latencies, q / 100)) for q in (50, 95, 99)}}
    row["met"] = row["failed"] == 0 and row["p95_ms"] <= P95_TARGET_MS
    return row


def run(url: str, rates: list[int], seconds: float, wait_s: float = 60) -> list[dict]:
    parts = urlsplit(url)
    host, port = parts.hostname or "127.0.0.1", parts.port or 80
    rows = []
    with ThreadPoolExecutor(WORKERS) as pool:
        deadline = time.monotonic() + wait_s   # also warms the server up; not counted
        while not all([post(host, port, question) for question in QUESTIONS]):
            if time.monotonic() > deadline:
                raise SystemExit(f"{url} is not answering the sample questions")
            time.sleep(1)
        for rps in rates:
            rows.append(step(pool, host, port, rps, seconds))
            print(json.dumps(rows[-1]), file=sys.stderr, flush=True)
            if not rows[-1]["met"]:
                break
    return rows


def markdown(rows: list[dict]) -> str:
    lines = ["| Requests/s | Answered/s | Failed | p50 | p95 | p99 | Target met |",
             "|---|---|---|---|---|---|---|"]
    lines += [f"| {r['rps']} | {r['answered_rps']} | {r['failed']} | {r['p50_ms']} ms | {r['p95_ms']} ms "
              f"| {r['p99_ms']} ms | {'yes' if r['met'] else '**no**'} |" for r in rows]
    best = max((r["rps"] for r in rows if r["met"]), default=0)
    lines += ["", f"Highest rate tested that met the target: **{best} requests/s**."]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--rates", type=int, nargs="+", default=[1, 5, 20, 80, 160, 240, 320, 480, 640])
    parser.add_argument("--seconds", type=float, default=8, help="length of each step")
    parser.add_argument("--out", type=Path, help="also write the results here as JSON")
    args = parser.parse_args()
    rows = run(args.url, args.rates, args.seconds)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(rows, indent=2) + "\n")
    print(markdown(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
