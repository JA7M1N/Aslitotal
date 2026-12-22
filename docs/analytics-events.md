# Analytics events

All product analytics go through one wrapper per app:

- Mobile: `apps/mobile/src/lib/analytics.ts`, `track(event, props)`
- Web: `apps/web/src/lib/analytics.ts`, `track(event, props)`

## Rules

1. **Consent first.** Nothing is sent unless the user turned on the `analytics` consent
   (mobile: Profile → "Share anonymous usage analytics", which also writes a `consents` row;
   web: `setConsent(true)`). Withdrawing consent stops sending immediately, and the mobile
   analytics id is thrown away, so a later opt-in starts a new, unlinkable id.
2. **No PII in props.** Props pass an allow-list in the wrapper; anything else is dropped.
   Pincode is allowed (6 digits only). Coordinates, names, phone numbers, emails, addresses,
   search text and item names are never sent. String values longer than 64 chars are dropped.
3. **Anonymous id only.** Events carry a random analytics-only id: not the user id, not the
   device id. Person profiles and IP capture are off.
4. **Sink.** PostHog (`POSTHOG_KEY` / `POSTHOG_HOST` for the app, `NEXT_PUBLIC_POSTHOG_KEY` /
   `NEXT_PUBLIC_POSTHOG_HOST` for the web). An empty key keeps everything on the device.

## Funnel events

| Event | Where | Props |
| --- | --- | --- |
| `onboarding_completed` | Memberships step, first run | `members` (count) |
| `search_performed` | Search results returned | `query_length`, `result_count`, `pincode` |
| `item_added` | Item added to the cart | `source` |
| `compare_viewed` | Results screen shown | `options`, `has_split` |
| `split_shown` | Results include a 2-app split | `platforms` (e.g. `blinkit+zepto`) |
| `deeplink_clicked` | "Open in app" tapped | `platform`, `kind`, `rank` |
| `verification_submitted` | Checkout screenshot text uploaded | `platform`, `pincode`, `with_quote` |
| `xray_completed` | Fee X-ray parsed and shown | `status`, `fees` (count) |
| `alert_created` | Price alert saved | `pincode`, `target` (`price` or `unit_price`) |
| `report_viewed` | Savings tab / monthly report opened | `months` |
| `share_card_created` | Share image made | `card` (`savings` or `xray`) |

## UI detail events (mobile)

`option_expanded`, `checklist_copied`, `return_nudge_shown`, `return_nudge_tapped`,
`xray_viewed`, `xray_shared`, `shared_text_received`. Same rules apply.

## Admin console (web)

`admin_rule_published` (`platform`). Only sent if the admin has granted consent in that browser.

## KPIs

The admin dashboard (`/admin`) reads `GET /v1/admin/kpis`, computed from the database rather
than from analytics events, so the numbers hold even for users who never opt in:
activation, weekly compares per WAU, verification rate, quote accuracy (within ₹10),
median verified saving, D30 retention and deep-link CTR, each with its sample size and the
blueprint's target.
