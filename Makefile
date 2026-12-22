SHELL := /bin/bash
COMPOSE_FILES := -f infra/docker-compose.yml
ifdef EXTRA_CA_CERT
COMPOSE_FILES += -f infra/docker-compose.extra-ca.yml
endif
COMPOSE := docker compose $(COMPOSE_FILES)
UV := uv run --frozen
PY_TEST_ENV := ENVIRONMENT=test

.PHONY: install up down logs test test-py test-ts lint lint-py lint-ts fmt migrate seed import-pincodes import-golden refresh-prices storage-init eval-matching rebuild-embeddings gen-client load-compare

install: ## Install Python (uv) and JS dependencies
	uv sync --frozen --all-packages
	cd apps/web && npm ci
	cd apps/mobile && npm ci
	cd packages/shared-ts && npm ci

up: ## Build and start postgres, redis, objectstore, api, worker, web
	$(COMPOSE) up -d --build --wait
	$(MAKE) storage-init

storage-init: ## Create the screenshot bucket with its 7-day lifecycle rule (idempotent)
	$(COMPOSE) exec -T api python -m app.storage

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f --tail=100

migrate: ## Apply Alembic migrations inside the api container
	$(COMPOSE) exec -T api alembic upgrade head

seed: ## Seed reference data (idempotent)
	$(COMPOSE) exec -T api python -m app.db.seed

seed-verifications: ## Dev only: 30 synthetic matched verifications + accuracy stats
	$(COMPOSE) exec -T api python -m app.accuracy.seed $(ARGS)

import-pincodes: ## make import-pincodes FILE=path/to/pincodes.csv
	@test -n "$(FILE)" || (echo "usage: make import-pincodes FILE=path.csv" && exit 1)
	$(COMPOSE) exec -T api python -m app.location.import_pincodes - < $(FILE)

import-golden: ## make import-golden FILE=services/api/fixtures/golden_sample.csv
	@test -n "$(FILE)" || (echo "usage: make import-golden FILE=path.csv" && exit 1)
	$(COMPOSE) exec -T api python -m app.catalog.import_golden - < $(FILE)

refresh-prices: ## make refresh-prices CLUSTER=tdr1w [ADAPTER=mock]
	@test -n "$(CLUSTER)" || (echo "usage: make refresh-prices CLUSTER=<geohash5>" && exit 1)
	$(COMPOSE) exec -T worker python -m worker.enqueue refresh_golden_prices $(CLUSTER) $(ADAPTER)

eval-matching: ## Precision/recall + confusion table of the matcher on the labelled eval set
	cd packages/core && $(UV) python -m tests.matching.evaluate

rebuild-embeddings: ## Encode products missing an embedding (worker job)
	$(COMPOSE) exec -T worker python -m worker.enqueue rebuild_embeddings

test: test-py test-ts

test-py: ## Python tests (needs postgres + redis from `make up`)
	cd packages/core && $(PY_TEST_ENV) $(UV) pytest
	cd services/api && $(PY_TEST_ENV) $(UV) pytest
	cd services/workers && $(PY_TEST_ENV) $(UV) pytest

test-ts:
	cd apps/mobile && npx jest --ci

lint: lint-py lint-ts

lint-py:
	$(UV) ruff check .
	$(UV) ruff format --check .
	cd packages/core && $(UV) mypy asli_core
	cd services/api && $(UV) mypy app
	cd services/workers && $(UV) mypy worker

lint-ts:
	cd apps/web && npm run lint && npm run typecheck
	cd apps/mobile && EXPO_NO_TELEMETRY=1 npx expo lint && npx tsc --noEmit

fmt:
	$(UV) ruff check --fix .
	$(UV) ruff format .
	npx --yes prettier@3 --write "apps/web/src/**/*.{ts,tsx,css}" "apps/mobile/{src,__tests__}/**/*.{ts,tsx}" "packages/shared-ts/src/index.ts"

load-compare: ## Locust load test of POST /v1/compare (20 users, 60 s) against localhost:8000
	uvx locust -f infra/load/compare.py --host http://localhost:8000 --headless -u 20 -r 5 -t 60s

gen-client: ## Regenerate the TS client from the running API's OpenAPI schema
	cd packages/shared-ts && npm run generate && npm run typecheck
