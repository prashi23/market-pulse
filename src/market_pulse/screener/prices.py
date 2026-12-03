"""Latest-price sources for `GET /prices`.

Normal mode reads the Valkey hash `latest` that cache_writer keeps up to date. Demo mode has
no Kafka or Valkey, so it runs the feed Simulator in a background thread in this process.
"""

from __future__ import annotations

import threading
import time

from ..feed import Simulator


class SimulatedPrices:
    def __init__(self, interval_s: float = 0.5, seed: int | None = None):
        self.interval_s = interval_s
        self.sim = Simulator(seed=seed)
        self._lock = threading.Lock()
        self._latest: dict[str, dict] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._step()  # serve prices immediately, before the first interval passes

    def _step(self) -> None:
        ticks = self.sim.step(self.interval_s, int(time.time() * 1000))
        with self._lock:
            for t in ticks:
                self._latest[t.symbol] = {"price": t.price, "ts_ms": t.ts_ms}

    def _run(self) -> None:
        while not self._stop.wait(self.interval_s):
            self._step()

    def start(self) -> SimulatedPrices:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="demo-prices", daemon=True)
            self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)

    def latest(self) -> dict[str, dict]:
        with self._lock:
            return {k: dict(v) for k, v in self._latest.items()}
