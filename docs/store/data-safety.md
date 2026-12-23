# Play Console Data safety: answer sheet

Answers reflect the code at `v0.1.0`. Re-check this sheet whenever a data flow changes; the review
checklist at the bottom must be signed off before each production release.

## Overview questions

| Question | Answer |
|---|---|
| Does your app collect or share any of the required user data types? | Yes |
| Is all user data encrypted in transit? | Yes (HTTPS only; Caddy TLS behind Cloudflare) |
| Do you provide a way for users to request that their data is deleted? | Yes: in-app (Profile → Privacy → Delete account) and by email to the grievance officer |
| Data deletion URL | https://aslitotal.example/privacy (section on deleting your data) |

## Data types

| Category / type | Collected | Shared | Optional? | Purpose | Notes (code) |
|---|---|---|---|---|---|
| Location → Approximate location | Yes | No | Optional (user can type a pincode) | App functionality | Foreground permission used once; only pincode and lat/lng rounded to 3 dp (~100 m) are stored (`addresses.lat_r/lng_r`). Precise location is never stored. |
| Location → Precise location | No | — | — | — | The OS may return a precise fix; it is rounded on the device before upload. Answer "approximate" per Play's definition of what is collected. |
| Photos and videos → Photos | Yes | No | Optional | App functionality | Only screenshots the user picks or shares (Fee X-ray, verification). PII is blurred on the device first; files are deleted within 7 days; parsed prices/fees kept. Processed ephemerally? No (stored up to 7 days). |
| Financial info → Purchase history | Yes | No | Optional | App functionality, analytics (aggregated) | Cart contents and checkout totals from shared screenshots and saved carts. Not linked to payment details. |
| App activity → App interactions | Yes | No | Optional (consent toggle, off by default) | Analytics | PostHog events with an analytics-only random id, only after `analytics` consent (`apps/mobile/src/lib/analytics.ts`). |
| App info and performance → Crash logs | Yes | No | Required when enabled | App functionality (stability) | Sentry with scrubbing; no screenshots or view hierarchy. |
| App info and performance → Diagnostics | Yes | No | Required when enabled | App functionality | Sentry performance traces at 5% sampling. |
| Device or other IDs | Yes | No | Required | App functionality, fraud prevention | Random install id for anonymous sessions; Expo push token if notifications are allowed. Not the advertising id. |
| Personal info → Name, email, phone, address | No | — | — | — | Google sign-in stores only the account's stable id (`auth_sub`), not name or email. Addresses are pincode + label only. |
| Messages, contacts, calendar, audio, files, health, web history | No | — | — | — | Not accessed. |

### "Shared" answers

Nothing is shared with third parties as defined by Play. Service providers acting for us
(hosting, object storage, Sentry, PostHog) are processors and are not "sharing". B2B datasets
contain only aggregated, consented, k-anonymised statistics with no user-level data
(`docs/b2b-data-policy.md`), which Play treats as not shared user data; confirm with counsel.

## Security practices

- Data encrypted in transit: Yes.
- Deletion request mechanism: Yes.
- Committed to the Play Families policy: Not applicable (not directed at children).
- Independent security review: No (not yet).

## Review checklist (sign before each production release)

- [ ] Permissions in the built AAB (`aapt2 dump permissions`) are only: INTERNET,
      ACCESS_NETWORK_STATE, ACCESS_COARSE_LOCATION and ACCESS_FINE_LOCATION (foreground),
      POST_NOTIFICATIONS, plus notification plumbing (VIBRATE, RECEIVE_BOOT_COMPLETED, WAKE_LOCK).
      None of READ_MEDIA_*, storage, CAMERA, RECORD_AUDIO, background location, accessibility
      service or QUERY_ALL_PACKAGES (these are in `android.blockedPermissions`).
- [ ] Location rounding to 3 dp verified in `apps/mobile/src/lib/pincode.ts` and API.
- [ ] Analytics sends nothing with the consent off (test `analytics.test.ts`).
- [ ] Screenshot retention job ran in the last 24 h and bucket lifecycle rule exists.
- [ ] Delete account flow tested end to end on the release build.
- [ ] Sentry scrubbing tests pass (API, web, mobile).
- Signed off by: ________  Date: ________
