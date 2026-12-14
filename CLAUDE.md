# CLAUDE.md — AsliTotal

Project context for coding agents. Run the build prompts in order; commit each as `PNN: <title>`.

```
PROJECT: AsliTotal — Android-first consumer app that compares the FULL landed cart total
(items + delivery, handling, small-cart, surge/rain, late-night fees, minimum-order rules,
membership effects) across Indian quick-commerce platforms by pincode, and recommends the
cheapest single app or best 2-app split. Differentiators: checkout-verified accuracy,
"Fee X-ray" (parse a user's own cart/checkout screenshot), household savings tracker,
and a B2B price-intelligence API/dashboard built on aggregated, consented data.

PLATFORM IDS (fixed enum): blinkit, zepto, instamart, flipkart_minutes, bb_now,
amazon_now, jiomart, dmart_ready

MONOREPO LAYOUT
  apps/mobile        React Native (Expo dev build, TypeScript, expo-router), Android-first
  apps/web           Next.js (TypeScript, App Router): admin console, B2B dashboard, public fee pages
  services/api       Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2
  services/workers   Python 3.12, arq (Redis) background jobs; shares code with api via packages/
  packages/core      Python package "asli_core": domain models, fee engine, optimiser, matching, parsing
  packages/fee-rules JSON fee configs + JSON Schema (fee_rules.schema.json)
  packages/shared-ts Generated TypeScript API client + shared types (from OpenAPI)
  infra/             docker-compose.yml, Dockerfiles, deploy scripts
  docs/              ADRs, privacy policy drafts, runbooks

INFRA: Postgres 16 + pgvector, Redis 7, Docker Compose locally. Sentry, PostHog.

CONVENTIONS
- Money: integer paise everywhere (int). Never floats for money. Display as ₹ with 2dp only when non-integer.
- Time: store UTC (timestamptz); compute time-of-day rules in Asia/Kolkata.
- IDs: UUIDv7 strings for entities; platform ids are the fixed enum above.
- Every price/fee value carries: source (contributed|licensed|mock|public_page), observed_at, confidence (0..1).
- Quotes return total_min, total_expected, total_max (paise), confidence, rule_set_version ids, explanation[].
- Python: ruff + mypy (strict in packages/core), pytest, >=85% coverage for packages/core.
- TS: eslint + prettier + tsc strict; jest / react-native-testing-library.
- API: REST under /v1, JSON, OpenAPI auto-generated; errors as {"error": {"code","message"}}.
- Config via env vars (pydantic-settings); no secrets in repo; .env.example kept current.

COMPLIANCE RULES (NON-NEGOTIABLE)
- NEVER write code that logs into Blinkit/Zepto/Instamart/etc., stores or uses user platform
  credentials/cookies/OTPs, bypasses captchas or bot protection, rotates residential proxies to
  evade blocks, or automates other apps via Android accessibility services.
- Data sources are adapters with compliance flags (tos_reviewed, legal_opinion_ref, max_rps,
  allowed_uses, enabled). The adapter runner refuses to run an adapter whose flags fail.
- Prefer user-contributed data (screenshots/share sheet, with consent) and licensed providers.
- On-device PII redaction before upload; uploaded screenshots deleted within 7 days; keep parsed facts only.
- Store facts (price, pack size, availability), not platform images or long descriptions.
- Sponsored content is always labelled "Sponsored" and never changes cheapest-total ranking.
- Show "Not affiliated with any platform" in the app and on the web.

CORE DATA MODEL (Postgres)
users(id, auth_provider, auth_sub, created_at, deleted_at)
consents(id, user_id, purpose[contribute_prices|b2b_aggregate|analytics|marketing], version, granted, ts)
households(id, owner_user_id, name, plan)
user_memberships(user_id, platform_id, membership[zepto_club|swiggy_one|amazon_prime|other], active, updated_at)
pincodes(pincode PK, city, state, lat, lng, cluster_id)
addresses(id, user_id, pincode, lat_r, lng_r, label)            -- lat/lng rounded to 3dp
platforms(id PK enum, name, deep_link_template, web_url, affiliate_network, active)
platform_coverage(platform_id, pincode, status[serviceable|unserviceable|unknown], observed_at, source)
products(id, brand, name, variant, net_qty, unit[g|ml|pcs], pack_count, category, ean NULL,
         is_golden, norm_key, embedding vector(384))
platform_listings(id, platform_id, product_id NULL, platform_title, platform_ref, pack_desc,
                  match_status[auto|review|confirmed|rejected|none], match_score)
price_observations(id, listing_id, pincode, price_paise, mrp_paise NULL, in_stock, observed_at,
                   source, source_ref, confidence, contributor_user_id NULL)
fee_rule_sets(id, platform_id, version, scope_city, scope_pincodes text[], config jsonb,
              status[draft|active|retired], effective_from, effective_to, author, source_note, created_at)
fee_observations(id, platform_id, pincode, fee_type, amount_paise, cart_subtotal_paise,
                 observed_local_time, condition_tags text[], verification_id, observed_at)
carts(id, user_id, pincode, name, is_regular, created_at); cart_items(cart_id, product_id, qty)
quotes(id, cart_id, user_id, pincode, context jsonb, created_at)
quote_options(id, quote_id, kind[single|split], platforms text[], subtotal_paise, fees jsonb,
              total_min, total_expected, total_max, confidence, missing jsonb, rule_set_ids uuid[], rank)
verifications(id, user_id, quote_id NULL, platform_id, parsed jsonb, actual_total_paise,
              error_paise NULL, status[pending|parsed|matched|rejected], image_key NULL, image_deleted_at)
accuracy_stats(platform_id, pincode_cluster, time_band, window_days, n, pct_within_1000, mae_paise, bias_paise, computed_at)
savings_ledger(id, household_id, user_id, month, fees_paid_paise, avoidable_fees_paise, savings_paise)
alerts(id, user_id, product_id, pincode, target_unit_price_paise NULL, target_price_paise NULL, active)
affiliate_clicks(id, user_id, quote_option_id, platform_id, network, click_ref, ts)
affiliate_conversions(id, network, click_ref, amount_paise, status, ts)
sponsored_placements(id, brand, product_id, slot, label_text, starts_at, ends_at, active)
b2b_orgs(id, name, plan); b2b_api_keys(id, org_id, key_hash, scopes, rate_limit_per_min, revoked_at)
b2b_watchlists(id, org_id, product_ids uuid[], pincodes text[])
data_source_flags(adapter_id PK, tos_reviewed, legal_opinion_ref, max_rps, allowed_uses text[], enabled, updated_by, updated_at)
audit_log(id, actor, action, entity, entity_id, diff jsonb, ts)
```

## Local commands

- `make up` / `make down`: start / stop the Docker Compose stack (postgres, redis, api, worker, web)
- `make migrate`, `make seed`: apply Alembic migrations / seed reference data
- `make test`, `make lint`, `make fmt`: Python + TS checks
- `make gen-client`: regenerate `packages/shared-ts` from the running API's OpenAPI
