"""Export the screener page as a static demo (no server), e.g. for GitHub Pages.

    uv run python -m market_pulse.static_demo --out dist/static-demo [--readme-url URL]

Every recorded answer is a real `/screen` response: the export runs the actual app in demo
mode (recorded translations, seeded data) through a TestClient and saves what it returns.
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from . import db
from .screener.api import STATIC_DIR, create_app, load_examples
from .screener.cache import SpecCache, normalise
from .screener.prices import SimulatedPrices
from .screener.recorded import RecordedTranslator
from .seed import write_seed

# No response headers on static hosts, so the page carries its own policy.
# (frame-ancestors is ignored in a meta tag, so it is left out here.)
STATIC_CSP = "default-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'self'"


def export(out: Path, readme_url: str | None = None) -> dict:
    examples = load_examples()
    if not examples:
        raise SystemExit("evals/questions.json not found; run from a checkout of the repo")

    with tempfile.TemporaryDirectory() as tmp:
        write_seed(Path(tmp))
        prices = SimulatedPrices()  # not started: one step gives the starting snapshot
        app = create_app(RecordedTranslator(), db.connect(tmp), SpecCache(None), demo=True,
                         live_prices=prices, examples=examples)
        http = TestClient(app)
        screens = {}
        for ex in examples:
            r = http.post("/screen", json={"question": ex["question"]})
            if r.status_code not in (200, 422):
                raise SystemExit(f"unexpected {r.status_code} for {ex['question']!r}: {r.text}")
            screens[normalise(ex["question"])] = {"status": r.status_code, "body": r.json()}
        snapshot = http.get("/prices").json()
        meta = http.get("/meta").json()

    meta |= {"mode": "static", "prices": "snapshot", "readme_url": readme_url}
    snapshot["source"] = "snapshot"

    if out.exists():
        shutil.rmtree(out)
    (out / "data").mkdir(parents=True)
    shutil.copytree(STATIC_DIR, out / "static", ignore=shutil.ignore_patterns("index.html"))
    page = (STATIC_DIR / "index.html").read_text()
    page = page.replace('<html lang="en">', '<html lang="en" data-mode="static">', 1)
    page = page.replace('<meta charset="utf-8">',
                        f'<meta charset="utf-8">\n  <meta http-equiv="Content-Security-Policy" '
                        f'content="{STATIC_CSP}">', 1)
    (out / "index.html").write_text(page)
    for name, data in (("meta", meta), ("screens", screens), ("prices", snapshot)):
        (out / "data" / f"{name}.json").write_text(json.dumps(data, indent=2, default=str) + "\n")
    return {"screens": len(screens), "symbols": len(snapshot["prices"])}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="dist/static-demo")
    parser.add_argument("--readme-url", default=None,
                        help="link shown to visitors for running the live version")
    args = parser.parse_args()
    stats = export(Path(args.out), args.readme_url or None)
    print(f"wrote {args.out}: {stats['screens']} recorded screens, {stats['symbols']} prices")
    if not args.readme_url:
        print("note: no --readme-url given; the page names the README without linking it")


if __name__ == "__main__":
    main()
