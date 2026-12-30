"""Screener HTTP API.

    POST /screen {"question": "large-cap tech, P/E under 20, up 5% this week"}
"""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Protocol

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import db
from ..snapshot import Snapshot
from .cache import SpecCache
from .compiler import compile_spec
from .spec import QuerySpec
from .translator import MODEL, TranslationError, Translator

STATIC_DIR = Path(__file__).parent / "static"
EVALS_PATH = Path(__file__).resolve().parents[3] / "evals" / "questions.json"
# The page loads nothing from other origins; say so to the browser too.
PAGE_CSP = ("default-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'self'; "
            "frame-ancestors 'none'")

STALE_AFTER_S = 120

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("screener")


class ScreenRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class ScreenResponse(BaseModel):
    question: str
    spec: QuerySpec
    sql: str
    params: list
    rows: list[dict]
    cached: bool
    elapsed_ms: int
    disclaimer: str = "Demo data for fictional companies. Not investment advice."


class PriceSource(Protocol):
    def latest(self) -> dict[str, dict]: ...


def load_examples(path: Path = EVALS_PATH) -> list[dict]:
    """Sample questions for the page, from the eval set (empty if the file isn't shipped)."""
    try:
        cases = json.loads(path.read_text())
    except (OSError, ValueError):
        return []
    return [{"question": c["question"],
             "refusal": bool(c["expect"].get("unsupported") or c["expect"].get("unsupported_or_no_sql"))}
            for c in cases]


def create_app(translator: Any, con, cache: SpecCache, valkey=None, *, demo: bool = False,
               live_prices: PriceSource | None = None, snapshot: Snapshot | None = None,
               examples: list[dict] | None = None) -> FastAPI:
    """`translator` is a Translator or anything with the same `translate(question)` method."""
    app = FastAPI(title="market-pulse screener")
    examples = load_examples() if examples is None else examples
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC_DIR / "index.html", headers={"Content-Security-Policy": PAGE_CSP})

    @app.get("/meta")
    def meta():
        prices = "simulator" if live_prices is not None else "valkey" if valkey is not None else None
        return {"mode": "demo" if demo else "live",
                "translator": "recorded" if demo else "claude",
                "model": None if demo else getattr(translator, "model", MODEL),
                "prices": prices,
                "examples": examples}

    @app.get("/healthz")
    def healthz():
        # Old data is still served: restarting this process would not bring the lake back.
        if snapshot is None:
            return {"status": "ok"}
        return {"status": "stale" if snapshot.age_s() > STALE_AFTER_S else "ok",
                "data_age_s": round(snapshot.age_s(), 1)}

    @app.post("/screen", response_model=ScreenResponse)
    def screen(req: ScreenRequest):
        start = time.perf_counter()
        spec = cache.get(req.question)
        cached = spec is not None
        if spec is None:
            try:
                spec = translator.translate(req.question)
            except TranslationError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            cache.set(req.question, spec)
        if spec.unsupported_reason:
            raise HTTPException(status_code=422, detail=spec.unsupported_reason)

        sql, params = compile_spec(spec)
        with con.cursor() as cur:   # its own cursor, so screens can run at the same time
            cur.execute(sql, params)
            cols = [d[0] for d in cur.description]
            rows = [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]
        log.info("screen q=%r cached=%s rows=%d", req.question, cached, len(rows))
        return ScreenResponse(question=req.question, spec=spec, sql=sql, params=params, rows=rows,
                              cached=cached, elapsed_ms=int((time.perf_counter() - start) * 1000))

    @app.get("/price/{symbol}")
    def price(symbol: str):
        if valkey is None:
            raise HTTPException(status_code=503, detail="live prices not configured")
        raw = valkey.hget("latest", symbol.upper())
        if raw is None:
            raise HTTPException(status_code=404, detail="no live price yet")
        return {"symbol": symbol.upper(), **json.loads(raw)}

    @app.get("/prices")
    def prices():
        if live_prices is not None:
            return {"source": "simulator", "prices": live_prices.latest()}
        if valkey is None:
            raise HTTPException(status_code=503, detail="live prices not configured")
        raw = valkey.hgetall("latest")
        return {"source": "valkey",
                "prices": {_text(k): json.loads(v) for k, v in sorted(raw.items())}}

    return app


def _text(v: bytes | str) -> str:
    return v.decode() if isinstance(v, bytes) else v


def main() -> None:
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    if os.getenv("MP_DEMO") == "1":
        # No Docker, no API key: recorded translations, seeded parquet, in-process simulated prices.
        from .prices import SimulatedPrices
        from .recorded import RecordedTranslator

        snapshot = Snapshot(db.connect(os.getenv("DATA_DIR", "data")))   # the data never changes
        app = create_app(RecordedTranslator(), snapshot.con, SpecCache(None), demo=True,
                         live_prices=SimulatedPrices().start())
        log.info("demo mode: recorded translations, simulated prices")
        uvicorn.run(app, host=os.getenv("HOST", "127.0.0.1"), port=port)
        return

    import redis

    from .ollama import client_for

    valkey = None
    if url := os.getenv("VALKEY_URL"):
        valkey = redis.Redis.from_url(url)
    snapshot = Snapshot(db.connect(os.getenv("DATA_DIR", "data"), db.iceberg_from_env())).start()
    model = os.getenv("SCREENER_MODEL") or MODEL
    app = create_app(Translator(client_for(model), model=model), snapshot.con, SpecCache(valkey),
                     valkey, snapshot=snapshot)
    uvicorn.run(app, host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
