"""The screener's answers come from memory, not from the lake.

Reading the live table for every request got slower as the table grew, and requests queued behind each
other. Here a background thread refreshes one small in-memory table and requests only read that. Bars
arrive once a minute, so data a few seconds old loses nothing. If the lake is down, screens keep working
on the last good data, and /healthz says how old it is.
"""

from __future__ import annotations

import logging
import threading
import time

import duckdb

log = logging.getLogger("snapshot")


class Snapshot:
    """`source` is a connection from db.connect; `con` serves an in-memory copy of its screener view."""

    def __init__(self, source: duckdb.DuckDBPyConnection, refresh_s: float = 10):
        self.source = source
        self.refresh_s = refresh_s
        self.con = duckdb.connect()
        self.con.execute("SET threads = 1")   # the table is tiny; run screens side by side instead
        columns = source.execute("DESCRIBE screener").fetchall()
        self.con.execute(f"CREATE TABLE screener ({', '.join(f'{c[0]} {c[1]}' for c in columns)})")
        self._insert = f"INSERT INTO screener VALUES ({', '.join('?' for _ in columns)})"
        self._stop = threading.Event()
        self.refresh()   # fail at startup if there is nothing to serve

    def refresh(self) -> None:
        from . import db

        started = time.monotonic()
        db.load_new_bars(self.source)
        rows = self.source.execute("SELECT * FROM screener").fetchall()
        # One transaction, so a request sees the old table or the new one, never a half-filled one.
        self.con.begin()
        try:
            self.con.execute("DELETE FROM screener")
            self.con.executemany(self._insert, rows)
            self.con.commit()
        except Exception:
            self.con.rollback()
            raise
        self.refreshed_at = started

    def age_s(self) -> float:
        return time.monotonic() - self.refreshed_at

    def start(self) -> Snapshot:
        threading.Thread(target=self._run, name="snapshot", daemon=True).start()
        return self

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(self.refresh_s):
            try:
                self.refresh()
            except Exception:
                log.exception("refresh failed; serving data that is %.0f s old", self.age_s())
