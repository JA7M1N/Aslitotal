# AsliTotal

Compare the full landed cart total (items + every fee) across Indian quick-commerce apps.
Not affiliated with any platform. See `CLAUDE.md` for the project context and conventions.

## Prerequisites

- Docker with Compose v2
- [uv](https://docs.astral.sh/uv/) and Python 3.12
- Node.js 22 + npm
- For the mobile app: Android Studio emulator (Expo dev build)

## First run

```bash
make install          # uv sync + npm ci for web, mobile and shared-ts
make up               # postgres (pgvector), redis, api :8000, worker, web :3000
make migrate          # alembic upgrade head
make seed             # platforms + data-source flags (idempotent)
curl localhost:8000/v1/health   # {"status":"ok","db":true,"redis":true}
make test && make lint
```

Open http://localhost:3000 and http://localhost:3000/admin.

Behind a TLS-intercepting proxy, export `EXTRA_CA_CERT=/path/to/ca.pem` before `make up`; the
image builds then trust that CA (it's passed as a BuildKit secret, not baked into the images).

### Pincodes

```bash
make import-pincodes FILE=services/api/fixtures/pincodes_sample.csv
curl "localhost:8000/v1/location/resolve?lat=12.935&lng=77.624"
```

### Golden catalogue

```bash
make import-golden FILE=services/api/fixtures/golden_sample.csv
curl "localhost:8000/v1/catalog/search?q=atta%205kg"
```

### Mobile

```bash
cd apps/mobile
API_BASE_URL=http://10.0.2.2:8000 npx expo run:android   # dev build on the emulator
```

The Home screen shows `API: ok` when it can reach the API.

### Screenshot contributions (Fee X-ray input)

The app reads a checkout/bill screenshot on the phone (ML Kit, dev build only), removes phone
numbers, emails, order ids and address lines, shows the user exactly what will be sent and asks for
`contribute_prices` consent. Only text is uploaded unless the user opts in to "Send image".

- `POST /v1/ingest/screenshot-text` queues `parse_verification` (worker): parsed facts go to
  `verifications.parsed`, `fee_observations` and contributed `price_observations`. Parses whose
  totals don't add up (± ₹1) get `needs_review` and write no facts.
- Images live in the `objectstore` service (S3-compatible) with a 7-day lifecycle rule
  (`make storage-init`); the daily `purge_images` job also deletes them and clears raw OCR text.
- `PARSER_LLM_FALLBACK=1` (+ `ANTHROPIC_API_KEY`) retries failed parses with Claude on the
  redacted text only; its output is schema-validated and re-checked locally.

### Product matching

Listings are matched to canonical products by EAN, then `norm_key`, then a rules-based fuzzy score
(same brand, quantity within ±10%, variant/pack agreement). Pack-count, fat % and flavour conflicts
are never auto-matched; uncertain cases go to `GET /v1/admin/matching/review`.
`make eval-matching` prints precision/recall on the labelled eval set. Candidate retrieval also uses
pgvector embeddings (`make rebuild-embeddings`); set `MATCHING_ENCODER=minilm` and install the
`embeddings` extra for the multilingual MiniLM model (default is a dependency-free hashing encoder).

### TypeScript client

With the API running: `make gen-client` regenerates `packages/shared-ts/src/schema.d.ts`.

## Layout

| Path | What |
|---|---|
| `apps/mobile` | Expo (React Native, expo-router) Android app |
| `apps/web` | Next.js: public pages, admin console, B2B dashboard |
| `services/api` | FastAPI + SQLAlchemy 2 + Alembic |
| `services/workers` | arq background jobs |
| `packages/core` | `asli_core`: domain, fees, optimiser, matching, parsing |
| `packages/fee-rules` | Versioned JSON fee configs |
| `packages/shared-ts` | Generated TS API client |
| `infra` | Docker Compose |
