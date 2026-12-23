# Adapter blocked or failing

**Alert:** `adapter_circuit_open` (from the ops watchdog), or Sentry errors from `jobs_sources`,
or the admin console's Data sources page shows repeated failures.

**Principle:** we never work around a block. No new proxies, no new user agents, no captcha
solving, no logins. A blocked source is switched off and the app relies on contributed and
licensed data until the source owner agrees otherwise.

## Steps

1. **Confirm.** `GET /v1/admin/ops` (admin token) shows which adapter is open and why
   (`ops:adapter_blocked:<id>` reason: `circuit_open`, HTTP 403/429, contract error).
2. **Switch it off.** Admin console → Data sources → set `enabled = false` for the adapter
   (`PATCH /v1/admin/data-sources/<adapter_id>`). The runner refuses disabled adapters, so the
   next scheduled refresh skips it. For the licensed provider you can also flip the
   `licensed_adapter` feature flag off (`PUT /v1/admin/flags/licensed_adapter`).
3. **Check the app degrades cleanly.** Run one compare for a launch-city pincode. Expect wider
   `total_min`/`total_max`, lower confidence, and "last seen" dates; no 5xx. Prices older than the
   refresh window are still shown with their age.
4. **Lean on contributed data.** Post in the beta group asking for checkout screenshots in the
   affected city (Fee X-ray / verification flow). Prioritise the parse-review queue.
5. **Licensed provider only:** open a ticket with the provider with the error samples and the
   time window. Check the usage dashboard for quota exhaustion before assuming a fault.
6. **Re-enable** only when the cause is fixed and, for anything other than an outage, after
   re-checking `tos_reviewed` and the legal note on the adapter's flags. Watch the next two runs.
7. **Log it** in the incident log.

## Do not

- Rotate proxies, change user agents or add retries to get past 403/429.
- Re-enable an adapter whose terms changed until legal review is updated.
