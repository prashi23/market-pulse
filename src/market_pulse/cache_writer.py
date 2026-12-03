"""Consumes `ticks` and keeps the latest price per symbol in Valkey (hash `latest`).

Flink handles windowed history into Iceberg; this tiny consumer covers the "what is the
price right now" path with millisecond reads.
"""

from __future__ import annotations

import json
import os


def apply_tick(cache, raw: bytes) -> None:
    tick = json.loads(raw)
    cache.hset("latest", tick["symbol"], json.dumps({"price": tick["price"], "ts_ms": tick["ts_ms"]}))


def main() -> None:
    import redis
    from confluent_kafka import Consumer

    cache = redis.Redis.from_url(os.getenv("VALKEY_URL", "redis://localhost:6379/0"))
    consumer = Consumer({
        "bootstrap.servers": os.getenv("KAFKA_BROKERS", "localhost:9092"),
        "group.id": "price-cache",
        "auto.offset.reset": "latest",
    })
    consumer.subscribe([os.getenv("TICKS_TOPIC", "ticks")])
    print("writing latest prices to valkey", flush=True)
    try:
        while True:
            msg = consumer.poll(1.0)
            if msg is None or msg.error():
                continue
            apply_tick(cache, msg.value())
    finally:
        consumer.close()


if __name__ == "__main__":
    main()
