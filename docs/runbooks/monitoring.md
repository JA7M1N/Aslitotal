# Monitoring, alerts and uptime

## Error tracking: Sentry

Enabled by setting a DSN; every component scrubs PII before sending (emails, phone numbers and
auth headers masked, coordinates rounded to 3 dp, user identity dropped).

| Component | Setting | Scrubber |
|---|---|---|
| API | `SENTRY_DSN` in `.env.prod` | `services/api/app/logging_filters.py` (`sentry_before_send`) |
| Worker | same env | same, installed in the worker `startup` hook |
| Web | `NEXT_PUBLIC_SENTRY_DSN` (build secret) / `SENTRY_DSN` (server) | `apps/web/src/lib/scrub.ts` |
| Mobile | `SENTRY_DSN` in the EAS build env | `apps/mobile/src/lib/scrub.ts`; screenshots and view hierarchy off |

## Alert rules (ops watchdog)

The worker runs `ops_watchdog` every minute. It evaluates the rules below from Redis counters
and the database, and posts to `ALERT_WEBHOOK_URL` (Slack, Discord or Google Chat incoming
webhook; payload `{"text": ...}`). A firing rule repeats at most every 30 minutes. Current state:
`GET /v1/admin/ops`.

| Rule | Fires when | First response |
|---|---|---|
| `api_5xx_rate` | 5xx > 2% of requests over the last 5 min (at least 50 requests) | Sentry, then `docker compose logs api` |
| `compare_p95_ms` | `/v1/compare` p95 > 1,500 ms over 5 min (at least 20 requests) | Check Postgres load, cache hit rate |
| `queue_depth` | arq queue > 1,000 jobs | Worker alive? Scale worker or pause refresh |
| `adapter_circuit_open` | any adapter marked blocked in the last hour | [adapter-blocked.md](adapter-blocked.md) |
| `fee_drift_alerts` | any unresolved fee drift alert | [wrong-fee-rule.md](wrong-fee-rule.md) |
| `retention_job` | last `run_retention` failed or is older than 26 h | Run it by hand; [privacy-incident.md](privacy-incident.md) if screenshots are past 7 days |

If the worker itself is down, the watchdog cannot alert, so the uptime check below also covers it.

## Uptime check

Use an external free checker (UptimeRobot, Better Stack or similar) every 1 minute on:

- `https://api.<domain>/v1/health` — expect HTTP 200 and `"status":"ok"` (checks DB and Redis)
- `https://<domain>/` — expect HTTP 200 and the text "Not affiliated with any platform"

Alert by email and phone push to the on-call founder. Add a heartbeat monitor that the worker
pings hourly if the checker supports it.

## Backups and restore drills

Nightly `infra/prod/backup.sh` (02:00 IST). Monthly restore drill into a scratch database with
`infra/prod/restore.sh`; record the date and result here.

| Date (IST) | Dump | Result |
|---|---|---|
| 23 Dec 2026 | local stack, `aslitotal-drill-…dump` (0.7 MB) | Restored into `aslitotal_restore`; alembic `0012_release`, 8 platforms, 50 products, 5,644 price observations |

## Feature flags

`split_optimiser`, `llm_fallback`, `licensed_adapter`, `b2b_api`. Defaults come from code,
`FLAG_<NAME>` env vars override them, and admin changes (`PUT /v1/admin/flags/<key>`, audited)
override both. Use them as kill switches during incidents.
