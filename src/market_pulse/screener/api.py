"""Screener HTTP API.

    POST /screen {"question": "large-cap tech, P/E under 20, up 5% this week"}
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .. import db
from .cache import SpecCache
from .compiler import compile_spec
from .spec import QuerySpec
from .translator import TranslationError, Translator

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


def create_app(translator: Translator, con, cache: SpecCache, valkey=None) -> FastAPI:
    app = FastAPI(title="market-pulse screener")
    lock = threading.Lock()  # one DuckDB connection; serialise access

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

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
        with lock:
            cur = con.execute(sql, params)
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

    return app


def main() -> None:
    import anthropic
    import redis
    import uvicorn

    valkey = None
    if url := os.getenv("VALKEY_URL"):
        valkey = redis.Redis.from_url(url)
    con = db.connect(os.getenv("DATA_DIR", "data"), db.iceberg_from_env())
    app = create_app(Translator(anthropic.Anthropic()), con, SpecCache(valkey), valkey)
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))


if __name__ == "__main__":
    main()
