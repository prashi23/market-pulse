from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

import pytest

from market_pulse import db
from market_pulse.seed import write_seed
from market_pulse.snapshot import Snapshot

DAY = date(2026, 12, 30)


@pytest.fixture
def lake(tmp_path, monkeypatch):
    """db.connect with the Iceberg table replaced by a local one of the same shape."""
    def attach(con, cfg):
        con.execute("ATTACH ':memory:' AS lake; CREATE SCHEMA lake.market")
        con.execute("CREATE TABLE lake.market.bars_1m (symbol VARCHAR, window_start TIMESTAMP, close DOUBLE)")
        bar(con, "NOVA", 9, 0, 100)

    monkeypatch.setattr(db, "_attach_iceberg", attach)
    write_seed(tmp_path, end=DAY)
    return db.connect(tmp_path, {"catalog_uri": "unused"})


def bar(con, symbol, hour, minute, close, day=30):
    con.execute("INSERT INTO lake.market.bars_1m VALUES (?, ?, ?)",
                [symbol, datetime(2026, 12, day, hour, minute), close])


def price(con, symbol="NOVA"):
    return con.execute("SELECT price FROM screener WHERE symbol = ?", [symbol]).fetchone()[0]


def test_refresh_picks_up_new_bars_and_keeps_the_latest(lake):
    snapshot = Snapshot(lake)
    assert price(snapshot.con) == 100
    bar(lake, "NOVA", 9, 1, 120)
    assert price(snapshot.con) == 100   # nothing changes until the refresh
    snapshot.refresh()
    assert price(snapshot.con) == 120


def test_a_bar_that_lands_late_for_another_symbol_is_not_missed(lake):
    snapshot = Snapshot(lake)
    bar(lake, "NOVA", 9, 5, 130)
    snapshot.refresh()
    bar(lake, "QBIT", 9, 4, 77)   # an earlier minute, committed after a later one
    snapshot.refresh()
    assert price(snapshot.con, "QBIT") == 77
    assert price(snapshot.con) == 130


def test_only_recent_bars_are_read(lake):
    snapshot = Snapshot(lake)
    bar(lake, "NOVA", 12, 0, 140)
    snapshot.refresh()
    bar(lake, "QBIT", 9, 0, 1)   # hours behind: outside the overlap, so never scanned
    before = price(snapshot.con, "QBIT")
    snapshot.refresh()
    assert price(snapshot.con, "QBIT") == before


def test_a_new_day_moves_the_old_close_to_yesterday(lake):
    snapshot = Snapshot(lake)
    bar(lake, "NOVA", 0, 0, 110, day=31)
    snapshot.refresh()
    row = snapshot.con.execute("SELECT price, change_1d_pct FROM screener WHERE symbol = 'NOVA'").fetchone()
    assert row == (110, 10)


def test_a_failed_refresh_keeps_the_last_good_data(lake):
    snapshot = Snapshot(lake)
    age = snapshot.refreshed_at
    lake.execute("DROP TABLE lake.market.bars_1m")
    with pytest.raises(Exception, match="bars_1m"):
        snapshot.refresh()
    assert price(snapshot.con) == 100
    assert snapshot.refreshed_at == age


def test_readers_never_see_a_half_filled_table(lake):
    snapshot = Snapshot(lake)
    want = snapshot.con.execute("SELECT count(*) FROM screener").fetchone()[0]

    def read(_):
        with snapshot.con.cursor() as cur:
            return cur.execute("SELECT count(*) FROM screener").fetchone()[0]

    with ThreadPoolExecutor(8) as pool:
        counts = pool.map(read, range(2000))
        for _ in range(50):
            snapshot.refresh()
    assert set(counts) == {want}


def test_backfill_replays_history_in_order_then_goes_live():
    import time
    from itertools import islice

    from market_pulse.feed import Simulator
    from market_pulse.universe import UNIVERSE

    started = time.time() * 1000
    ticks = list(islice(Simulator(seed=1).stream(30, backfill_min=5, speedup=1e6), 11 * len(UNIVERSE)))
    times = [t.ts_ms for t in ticks]
    assert times == sorted(times)
    assert abs(times[0] - (started - 300_000)) < 2000
    assert times[-1] >= started - 1000
