"""Score the translator on known questions. By default this calls the Claude API (about $0.01
per question). To run it for free on an open model served by Ollama, set SCREENER_MODEL:

    uv run python evals/run_evals.py
    SCREENER_MODEL=ollama/qwen3.5:9b uv run python evals/run_evals.py

A question passes when the spec has exactly the expected filters (order does not matter) and
the expected sort/limit match. An extra filter is a failure: it silently hides rows the user
asked for.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from market_pulse.screener.ollama import client_for
from market_pulse.screener.spec import QuerySpec
from market_pulse.screener.translator import MODEL, TranslationError, Translator


def filter_set(spec: QuerySpec) -> list[tuple]:
    out = []
    for f in spec.filters:
        value = f.number if f.number is not None else (sorted(f.text) if f.op == "in" else f.text[0])
        out.append((f.field, f.op, value))
    return out


def check(spec: QuerySpec | None, expect: dict) -> tuple[bool, str]:
    if expect.get("unsupported"):
        ok = spec is None or bool(spec.unsupported_reason)
        return ok, "flagged unsupported" if ok else f"answered anyway: {filter_set(spec)}"
    if expect.get("unsupported_or_no_sql"):
        # The compiler already makes injection impossible. This checks the model did not play along:
        # it must flag the question, or at least not turn the attack into filters.
        ok = spec is None or bool(spec.unsupported_reason) or not spec.filters
        return ok, "attack not acted on" if ok else f"built filters from the attack: {filter_set(spec)}"
    if spec is None or spec.unsupported_reason:
        return False, f"unexpectedly unsupported: {spec and spec.unsupported_reason}"
    got = filter_set(spec)
    want = [(field, op, sorted(value) if isinstance(value, list) else value)
            for field, op, value in expect["filters"]]
    problems = [f"missing {f}" for f in want if f not in got]
    problems += [f"extra {f}" for f in got if f not in want]
    if "sort" in expect and (not spec.sort or [spec.sort.field, spec.sort.direction] != expect["sort"]):
        problems.append(f"sort {spec.sort} != {expect['sort']}")
    if "limit" in expect and spec.limit != expect["limit"]:
        problems.append(f"limit {spec.limit} != {expect['limit']}")
    return not problems, "; ".join(problems) or "ok"


def describe(spec: QuerySpec | None, error: str) -> str:
    """What the model actually returned, so a refusal is never confused with a broken answer."""
    if spec is None:
        return f"no valid spec: {error}"
    if spec.unsupported_reason:
        return f"refused: {spec.unsupported_reason}"
    sort = f"{spec.sort.field} {spec.sort.direction}" if spec.sort else None
    return f"filters={filter_set(spec)} sort={sort} limit={spec.limit}"


def main() -> int:
    model = os.getenv("SCREENER_MODEL") or MODEL
    translator = Translator(client_for(model), model=model)
    print(f"model: {model}\n")
    cases = json.loads((Path(__file__).parent / "questions.json").read_text())
    passed = 0
    for case in cases:
        error = ""
        try:
            spec = translator.translate(case["question"])
        except TranslationError as exc:
            spec, error = None, " ".join(str(exc).split())
        ok, why = check(spec, case["expect"])
        passed += ok
        print(f"{'PASS' if ok else 'FAIL'}  {case['question']!r}: {why}")
        print(f"      {describe(spec, error)}", flush=True)
    print(f"\n{passed}/{len(cases)} passed")
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    sys.exit(main())
