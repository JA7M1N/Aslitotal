# Data retention

What AsliTotal keeps, for how long, and what removes it. Periods are environment settings
(`services/api/app/config.py`, see `.env.example`); the values below are the defaults. The daily
`run_retention` worker job (22:00 UTC, 03:30 IST) applies them (`app/privacy/retention.py`), and
`tests/test_privacy.py` checks each one against a fixed clock.

| Data | Kept for | Then | Setting |
|---|---|---|---|
| Uploaded screenshots (object storage) | 7 days from upload | Object deleted; `image_deleted_at` set | `IMAGE_RETENTION_DAYS` |
| Raw OCR text (`verifications.raw_blocks`) | 30 days | Cleared; parsed facts kept | `RAW_OCR_RETENTION_DAYS` |
| Parsed facts (prices, fees, totals, pack sizes) | Indefinitely, without user id after account deletion | – | – |
| Quotes and quote options | 180 days | Deleted (verifications keep their facts) | `QUOTE_RETENTION_DAYS` |
| Affiliate clicks | 13 months (396 days) | Deleted | `AFFILIATE_CLICK_RETENTION_DAYS` |
| Server event logs (`notification_logs`, `b2b_usage`) | 395 days | Deleted | `ANALYTICS_RETENTION_DAYS` |
| Product analytics (PostHog, consented only) | As set in the PostHog project (target: 12 months) | Deleted by PostHog | PostHog project settings |
| User data exports (JSON in object storage) | 7 days | Object and row deleted | `USER_EXPORT_RETENTION_DAYS` |
| B2B CSV exports | 7 days | Bucket lifecycle rule on `b2b-exports/` | – |
| Deleted accounts (user row, consent history) | 30 days after the deletion request | Hard-deleted | `FINALIZE_AFTER_DAYS` |
| Application logs and Sentry events | Per log host / Sentry plan (target: 30 days) | – | Scrubbed of phones, emails and coordinates before they are written |

## Account deletion

`DELETE /v1/me` (Profile → Delete my account) acts immediately:

- signs the user out everywhere (access and refresh tokens are refused; the sign-in identity is
  cleared so the same Google account or device starts a fresh, empty account);
- deletes any screenshot still in storage and clears raw OCR text;
- detaches contributions (prices, checkouts, quotes, affiliate clicks) from the user id;
- deletes addresses, memberships, carts, alerts, push tokens, households owned, household
  memberships, savings rows and data exports;
- records every consent as withdrawn and writes an audit-log entry.

The remaining user row and consent history are removed 30 days later. Screenshots that could not
be deleted at once (storage outage) are retried by the daily sweep and are always gone within 7
days of upload.

## Consent withdrawal

Withdrawing `b2b_aggregate` removes the user's past and future prices from the B2B eligibility
view at once; the next nightly B2B build no longer counts them. Withdrawing `contribute_prices`
stops new screenshots from being added to shared prices. Withdrawing `analytics` stops the app
sending events.
