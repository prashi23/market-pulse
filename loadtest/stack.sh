#!/usr/bin/env bash
# Load-test the full stack with a live table that is hours old, against the code before snapshots.
#
# Flink normally commits one minute of bars at a time, which leaves many small files in the lake. Here the
# feed replays BACKFILL_MIN minutes at 60x with 1 s checkpoints, to build up files the same way but faster.
set -euo pipefail
cd "$(dirname "$0")/.."

readonly BEFORE_REF="${BEFORE_REF:-0987101794ca59a13094d278e491db4179c3a0cb}"
readonly BACKFILL_MIN="${BACKFILL_MIN:-480}"
readonly OUT="${OUT:-proof}"
export CHECKPOINT_INTERVAL=1s FEED_BACKFILL_MIN="${BACKFILL_MIN}" ANTHROPIC_API_KEY=unused COMPOSE_PROJECT_NAME=mpload
mkdir -p "${OUT}"

docker compose up -d --build
docker build -q -t mp-before "https://github.com/prashi23/market-pulse.git#${BEFORE_REF}"
docker run -d --name mp-before --network mpload_default --restart unless-stopped -p 8001:8000 \
  -e KAFKA_BROKERS=kafka:9092 -e VALKEY_URL=redis://valkey:6379/0 -e DATA_DIR=/data \
  -e ICEBERG_CATALOG_URI=http://iceberg-rest:8181 -e S3_ENDPOINT=s3:9000 -e ANTHROPIC_API_KEY=unused \
  mp-before sh -c "mp-seed --out /data && mp-screener" >/dev/null

in_app() { docker compose run --rm -T --no-deps feed python -c "$1"; }

# Put the sample translations in the cache, so no model is called.
in_app '
import json, os, sys, redis
from market_pulse.screener.cache import SpecCache
from market_pulse.screener.spec import QuerySpec
cache = SpecCache(redis.Redis.from_url(os.environ["VALKEY_URL"]))
for question, spec in json.load(sys.stdin)["specs"].items():
    cache.set(question, QuerySpec.model_validate(spec))
' < demo/recorded_specs.json

windows() {
  docker compose exec -T screener python -c '
import os
from market_pulse import db
con = db.connect(os.environ["DATA_DIR"], db.iceberg_from_env())
n = con.execute("SELECT count(DISTINCT window_start), count(*) FROM lake.market.bars_1m").fetchone()
print("\nBARS", *n)' 2>/dev/null | sed -n 's/^BARS //p' || echo "0 0"   # DuckDB prints progress bars to stdout too
}
ask() {   # seconds for one screen, or "failed"
  curl -sf -o /dev/null -m 60 -w '%{time_total}' "localhost:$1/screen" -H 'content-type: application/json' \
    -d '{"question": "top 5 biggest losers today"}' || echo failed
}

age() { curl -sf -m 10 localhost:8000/healthz | python3 -c 'import json, sys; print(json.load(sys.stdin)["data_age_s"])' || echo "?"; }

{ echo "| Minutes of bars | Rows | One screen, before | One screen, after | Age of data, after |"; echo "|---|---|---|---|---|"; } > "${OUT}/growth.md"
deadline=$((SECONDS + BACKFILL_MIN * 3 + 600))
while :; do
  read -r minutes rows <<< "$(windows)"
  if ((minutes > 0)); then
    echo "| ${minutes} | ${rows} | $(ask 8001) s | $(ask 8000) s | $(age) s |" | tee -a "${OUT}/growth.md"
  fi
  ((minutes >= BACKFILL_MIN - 5)) && break
  if ((SECONDS > deadline)); then echo "only ${minutes} minutes of bars were written" >&2; exit 1; fi
  sleep 45
done

# One version at a time, so they do not compete for the CPU.
measure() {   # name, port, extra arguments
  python3 loadtest/loadtest.py --url "http://127.0.0.1:$2" --out "${OUT}/$1.json" "${@:3}" > "${OUT}/$1.md" \
    || echo "Not answering." > "${OUT}/$1.md"
}
docker compose stop screener;  measure before 8001; docker stop mp-before
docker compose start screener; measure after 8000;  docker start mp-before

# The lake goes away: which version still answers?
measure warm-before 8001 --rates 1 --seconds 5
docker compose stop s3
sleep 15
measure outage-before 8001 --rates 1 --seconds 10
measure outage-after 8000 --rates 5 --seconds 10
curl -s localhost:8000/healthz > "${OUT}/outage-healthz.json"

{
  echo "## One screen as the live table grows"; cat "${OUT}/growth.md"
  echo; echo "## Before"; cat "${OUT}/before.md"
  echo; echo "## After"; cat "${OUT}/after.md"
  echo; echo "## With object storage stopped"
  echo "Before:"; echo; cat "${OUT}/outage-before.md"
  echo; echo "After:"; echo; cat "${OUT}/outage-after.md"
  echo; echo "\`/healthz\` after: \`$(cat "${OUT}/outage-healthz.json")\`"
} | tee "${OUT}/results.md"
