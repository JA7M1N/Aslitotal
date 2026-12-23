# Monthly running costs

Baseline: blueprint section 18. **All figures are estimates in INR, ex-GST, salaries excluded.
Replace them with real quotes and invoices** as accounts are opened; keep the "Actual" column
current each month.

## Baseline estimate

| Item | MVP / beta | Post-launch (one city, ~10–20K MAU) | Actual (fill in) |
|---|---|---|---|
| Cloud compute (API + workers, 1–2 small VMs, India region) | ₹2,500–6,000 | ₹6,000–15,000 | |
| Postgres (self-hosted on the VPS with nightly backups, or managed) | ₹0–3,000 | ₹3,000–8,000 | |
| Redis | ₹0–1,000 | ₹1,000–2,500 | |
| Object storage (short-retention screenshots, backups) | ₹100–500 | ₹500–1,500 | |
| Licensed data provider (placeholder; pricing not confirmed) | ₹5,000–20,000 | ₹15,000–50,000 | |
| LLM/vision fallback for OCR and matching (flag `llm_fallback`, off by default) | ₹1,000–5,000 | ₹3,000–10,000 | |
| Monitoring and analytics (Sentry, PostHog free tiers; uptime checker free tier) | ₹0–2,000 | ₹0–5,000 | |
| Domain, email, SMS/OTP (Google sign-in only, so no SMS cost) | ₹500–2,000 | ₹2,000–6,000 | |
| Marketing tests (creator collabs, boosted reels) | ₹10,000–30,000 | ₹25,000–75,000 | |
| **Monthly total** | **~₹20k–70k** | **~₹55k–1.7L** | |

## One-time

| Item | Estimate | Actual |
|---|---|---|
| Google Play developer account | US$25 | |
| Legal opinion + privacy policy/terms review | ₹50,000–2,00,000 | |
| Trademark filing (name), incl. agent | ₹10,000–25,000 | |

## How the chosen architecture maps to the baseline

`infra/prod/` runs API, worker, web, Postgres, Redis and Caddy on **one VPS** in Mumbai or
Hyderabad (4 vCPU / 8 GB is a sensible start). That puts compute, Postgres and Redis together at
the low end of the baseline: roughly the "cloud compute" line alone, with the Postgres and Redis
lines near ₹0 until a managed database is needed. Cloudflare's free plan covers DNS, proxy and
basic DDoS protection. Object storage stays small because screenshots are deleted within 7 days;
nightly database dumps (14 days kept) are the larger share.

Levers that move the total most: whether the licensed provider is switched on (`licensed_adapter`
flag), LLM fallback usage (`llm_fallback`), and marketing spend.

## Review

Update monthly from invoices. Alert if any line exceeds its post-launch upper bound.
