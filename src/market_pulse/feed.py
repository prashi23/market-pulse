"""Price feed: simulates trades and publishes them to Kafka topic `ticks`.

The simulator uses geometric Brownian motion, so prices drift and jump like real ones.
The Kafka producer is only imported when the feed runs, so tests need no broker.
"""

from __future__ import annotations

import json
import math
import os
import random
import time
from collections.abc import Iterator
from dataclasses import dataclass

from .universe import UNIVERSE, Company

SECONDS_PER_YEAR = 252 * 6.5 * 3600  # trading seconds


@dataclass
class Tick:
    symbol: str
    price: float
    size: int
    ts_ms: int

    def to_json(self) -> bytes:
        return json.dumps(self.__dict__).encode()


class Simulator:
    def __init__(self, universe: tuple[Company, ...] = UNIVERSE, seed: int | None = None):
        self.rng = random.Random(seed)
        self.universe = universe
        self.prices = {c.symbol: c.start_price for c in universe}

    def step(self, dt_s: float, now_ms: int) -> list[Tick]:
        ticks = []
        for c in self.universe:
            sigma = c.volatility * math.sqrt(dt_s / SECONDS_PER_YEAR)
            shock = self.rng.gauss(0, 1)
            # occasional news jump, so screens like "up 5% this week" have something to find
            if self.rng.random() < 0.0005:
                shock += self.rng.choice((-1, 1)) * 40
            price = self.prices[c.symbol] * math.exp(-0.5 * sigma**2 + sigma * shock)
            self.prices[c.symbol] = max(price, 0.01)
            ticks.append(Tick(c.symbol, round(self.prices[c.symbol], 4),
                              self.rng.randint(1, 50) * 100, now_ms))
        return ticks

    def stream(self, interval_s: float = 0.5, backfill_min: float = 0, speedup: float = 60) -> Iterator[Tick]:
        """Live ticks. With backfill_min, first replay that many minutes at `speedup` times real time."""
        event = time.time() - backfill_min * 60
        due = time.monotonic()
        while backfill_min and event < time.time():
            yield from self.step(interval_s, int(event * 1000))
            event += interval_s
            due += interval_s / speedup
            time.sleep(max(0.0, due - time.monotonic()))
        while True:
            yield from self.step(interval_s, int(time.time() * 1000))
            time.sleep(interval_s)


def main() -> None:
    from confluent_kafka import Producer

    brokers = os.getenv("KAFKA_BROKERS", "localhost:9092")
    topic = os.getenv("TICKS_TOPIC", "ticks")
    interval = float(os.getenv("FEED_INTERVAL_S", "0.5"))
    producer = Producer({"bootstrap.servers": brokers, "linger.ms": 50, "acks": "all",
                         "enable.idempotence": True})
    print(f"publishing ticks for {len(UNIVERSE)} symbols to {brokers}/{topic}", flush=True)
    sent = 0
    for tick in Simulator().stream(interval, float(os.getenv("FEED_BACKFILL_MIN", "0"))):
        producer.produce(topic, key=tick.symbol, value=tick.to_json())
        sent += 1
        if sent % 1000 == 0:
            producer.flush()
            print(f"sent {sent} ticks", flush=True)
        producer.poll(0)


if __name__ == "__main__":
    main()
