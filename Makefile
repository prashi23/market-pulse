.PHONY: help test lint demo loadtest loadtest-stack static-demo up down logs seed screen evals

help:  ## show targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-10s %s\n", $$1, $$2}'

test:  ## unit tests (no Docker, no API key)
	uv run pytest -q

lint:  ## ruff
	uv run ruff check .

demo:  ## run the screener UI on :8000 with seeded data and recorded translations (no Docker, no API key)
	uv run mp-seed --out data
	MP_DEMO=1 DATA_DIR=data PORT=8000 uv run mp-screener

README_URL ?= https://github.com/prashi23/market-pulse#readme

static-demo:  ## write a server-free copy of the UI to dist/static-demo (README_URL=... to link the repo)
	uv run python -m market_pulse.static_demo --out dist/static-demo $(if $(README_URL),--readme-url "$(README_URL)")

up:  ## start the full streaming stack (needs Docker and ANTHROPIC_API_KEY)
	docker compose up -d --build
	@echo "Flink UI:  http://localhost:8081   API: http://localhost:8000/docs"

down:  ## stop the stack and delete its data
	docker compose down -v

logs:  ## follow logs
	docker compose logs -f --tail=50

seed:  ## write demo parquet data to ./data
	uv run mp-seed --out data

screen:  ## ask the screener a question: make screen Q="large-cap tech up 5% this week"
	@curl -s localhost:8000/screen -H 'content-type: application/json' \
	  -d "$$(python3 -c 'import json,sys; print(json.dumps({"question": sys.argv[1]}))' "$(Q)")" | python3 -m json.tool

loadtest:  ## find the traffic a running screener can take (start one first: make demo)
	python3 loadtest/loadtest.py $(LOADTEST_ARGS)

loadtest-stack:  ## compare old and new code on the full stack with a large live table (needs Docker)
	bash loadtest/stack.sh

evals:  ## score the translator against evals/questions.json (calls the API, ~$0.10)
	uv run python evals/run_evals.py
