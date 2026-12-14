# ADR 0001: Data sources and compliance gating

- Status: accepted
- Date: 2026-12-14

## Context

AsliTotal needs item prices, availability and fees from Indian quick-commerce platforms. Some
ways of getting that data breach platform terms or law (credential use, bot-protection
bypass, private APIs). We need a rule that keeps every source inside clear limits and lets us
switch any source off instantly.

## Decision

1. **Allowed sources** (in order of preference): user-contributed screenshots and shared
   text (with consent and on-device redaction), licensed data providers under contract,
   and, only after a written legal opinion, polite fetches of public no-login pages.
2. **Never built:** logging into platforms; storing or using a user's platform credentials,
   cookies or OTPs; captcha or bot-protection bypass; residential-proxy rotation to evade
   blocks; reverse-engineered private APIs; Android accessibility-service automation.
3. **Every source is an adapter** (`asli_core.sources.base.DataSourceAdapter`) called only
   through `AdapterRunner`, which refuses to run an adapter unless its row in
   `data_source_flags` has `enabled=true` and `tos_reviewed=true`, and the job's use
   (`consumer` / `b2b`) is in `allowed_uses`. The mock adapter needs no ToS review outside
   production, but `enabled=false` still switches it off.
4. The runner enforces `max_rps` (Redis token bucket), timeouts, at most 2 retries with
   exponential backoff, and a circuit breaker (5 consecutive failures opens it for 10 min).
5. `SOURCES_KILL_SWITCH=1` disables all non-contributed adapters at once.
6. The licensed-provider adapter sends only the API key the provider issued to us. Its
   endpoint and field mapping live in `provider_mapping.yaml`, outside code.

## Risk table (from the product blueprint, §9.1)

| # | Source | How | Coverage | Legal/ToS risk | Blocking risk | Decision |
|---|---|---|---|---|---|---|
| 1 | **User-contributed screenshots / bills (OCR)** | User shares a checkout, cart or bill screenshot. On-device OCR, PII redacted, text uploaded with consent. | Low at first, grows with users. Captures **real personalised fees**. | **Low** (user's own data, with consent) | None | **Primary (MVP)** |
| 2 | **Share-sheet product links/text** | User shares a product link or text from a QC app | Item-level | **Low** | None | **MVP** |
| 3 | **Licensed data provider** (e.g. QuickCommerceAPI: JSON search/item data by lat/lon, 100 free credits, pay-as-you-go) | Server calls the provider API under contract | Broad | **Low–Medium.** The provider itself says scraping storefronts "may violate platform terms". Get contractual warranties and indemnity, and check whether resale (B2B) is allowed. | Provider's problem | **MVP, for golden SKUs only, cached** |
| 4 | **Rate-limited public web pages (no login)** | Polite fetch of publicly accessible pages: robots.txt respected, low rate, ToS reviewed by a lawyer first | Partial; usually the anonymous no-pincode view | **Medium** | Medium | **Only after a legal opinion** |
| 5 | **On-device fetch on the user's behalf** (Rozmo-style) | App calls platform endpoints from the user's phone | Good | **Medium–High** (legally ambiguous per notes; Play policy needs checking) | Low–Medium | **Not in MVP; needs legal opinion** |
| 6 | **Server-side reverse-engineered private APIs** | Spoofed sessions, residential proxies | Good until it breaks | **High** (ToS breach; possible IT Act s.43 exposure if technical measures are bypassed; inference, needs counsel) | **High** (IPs fingerprinted within a few hundred requests, captchas; QuickCommerceAPI) | **Do not build** |
| 7 | **Credential-based / logged-in scraping, or accessibility-service automation** | Using the user's platform login or automating their app | Best fidelity | **Very high** | High | **Excluded** |
| 8 | **Platform/affiliate partnerships, brand feeds** | Affiliate networks; brands share their own price lists for B2B | Narrow | **Low** | None | Pursue opportunistically |

Every adapter carries **compliance flags**: `tos_reviewed`, `legal_opinion_ref`, `max_rps`, `allowed_use` (consumer / b2b_resale), `kill_switch`. The adapter runner refuses to start an adapter whose flags are missing or false.


## Consequences

- Coverage starts narrow (golden SKUs via the licensed provider, plus contributions) and grows
  with users. Accuracy is measured, not assumed (Prompt 14).
- Turning on a new source is a data change reviewed by an admin, with `legal_opinion_ref`
  recorded and an audit-log entry (Prompt 16), not a deploy.
