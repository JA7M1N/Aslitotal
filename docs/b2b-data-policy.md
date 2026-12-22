# B2B data policy

AsliTotal sells **aggregated** quick-commerce price, availability and fee data to brands through
the B2B API (`/b2b/v1`) and dashboard (`/b2b`). This page says what goes in, what never does, and
how small groups are protected. AsliTotal is not affiliated with any platform.

## What may feed B2B data

One SQL view, `b2b_eligible_observations` (migration `0010_b2b`), decides which price rows may be
used. Every B2B job and endpoint reads through it, or through tables built from it. A row qualifies
only if its listing is matched to a catalogue product (`auto` or `confirmed`) and it is one of:

| Source | Condition |
|---|---|
| `contributed` (a user's own screenshot or share) | The contributor's **latest** `b2b_aggregate` consent is a grant. Never consented, or revoked later: excluded, including history. |
| `licensed` (a data provider under contract) | The adapter's `data_source_flags.allowed_uses` includes `b2b`. |
| `mock` (development fixtures) | Only when the database setting `asli.b2b_include_mock` is `on`, which the jobs set only outside production. Never in production. |

`public_page` rows are never used for B2B.

Fee figures come from two places: the fee engine's published rule sets (for "typical fee load on a
₹500 basket") and fees read from users' shared checkouts (`fee_observations` linked to a
verification).

## What is published

Daily cells per **product × platform × pincode cluster × day** (`b2b_daily`): median and minimum
price, in-stock rate, observation count, 30-day low, median MRP and discount vs MRP, and fee load
for a ₹500 basket (engine estimate, plus a verified median when at least 3 matching orders exist).

Monthly **city fee index** (`fee_index_monthly`): average fees per order and the share of orders
with each fee type, per platform and city. The same numbers appear on the public
`/fee-index/[city]` pages.

## Suppression

- A daily cell built from **fewer than 5 distinct contributors** is stored and returned with
  `suppressed: true` and every value empty. The exception is a cell built entirely from provider
  data (licensed, or mock in development), which has no individual contributors to protect.
- A platform/city/month enters the fee index only with **at least 5 orders**.
- The smallest geographic unit is a pincode cluster, never an address or a single pincode's
  shoppers.

## No personal data

No B2B endpoint, export or public page returns user ids, contributor ids, device ids, addresses,
screenshots or any field that identifies a person. Tests assert that responses and CSV exports
contain no user or contributor fields. Contributor counts are aggregate integers only.

## Access and limits

- Organisations get API keys from an AsliTotal admin. Keys are shown once and stored as SHA-256
  hashes; they can be revoked at any time.
- Each key has a per-minute rate limit; each plan (`pilot`, `growth`, `enterprise`) caps
  watchlists, SKUs and pincodes per watchlist, history depth, exports per day and requests per
  day. Every successful call is metered in `b2b_usage`.
- CSV exports are written to object storage under `b2b-exports/`, shared through a short-lived
  signed URL, and deleted after 7 days.

## Withdrawal

When a user revokes `b2b_aggregate` consent their rows leave the view immediately. The next
nightly build (03:00 IST) recomputes recent cells without them; cells that fall below 5
contributors become suppressed.

## Contract

The OpenAPI document for the B2B API is served at `/b2b/v1/openapi.json`; a copy is kept in
[`docs/b2b-openapi.json`](b2b-openapi.json).
