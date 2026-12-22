# Affiliate links and sponsored placements

## Affiliate links

- `POST /v1/affiliate/click` logs an `affiliate_clicks` row with an opaque `click_ref` and
  returns the URL to open. If the platform has an **active** row in `affiliate_programs` and
  that network is configured (`*_LINK_TEMPLATE` + `*_PUBLISHER_ID`), the link is wrapped with
  `sub_id = click_ref`; otherwise the plain platform link is returned.
- Programme terms (payout notes, last checked date) are edited in the admin console
  (`/admin/affiliate`, admin role, audited). Nothing about a programme's terms is in code.
- Links never carry the user's identity.

## Conversions

- `POST|GET /v1/affiliate/postback/{cuelinks|earnkaro}`: authenticated by the shared secret
  (`?secret=` or `X-Postback-Secret`) or, with `*_POSTBACK_AUTH=hmac`, by
  `X-Signature: sha256=<hex HMAC-SHA256 of the raw body>`. Accepts query, form or JSON fields:
  `sub_id`/`subid`, `transaction_id`/`txn_id`, `commission`, `sale_amount`, `status`.
- Conversions are unique per `(network, transaction_id)`. A repeat updates status and amounts
  instead of adding a row.
- Networks without postbacks: `POST /v1/admin/affiliate/conversions/import?network=…` with the
  network's CSV export (same column names), admin role.
- Report: `GET /v1/admin/affiliate/report?months=6` (clicks, conversions, approved revenue,
  pending) by IST month, platform and network.

## Disclosure

The comparison screen and the web footer read: "We may earn a commission if you order via our
links. This never changes the ranking." The compare API returns it as `affiliate_disclosure`.

## Sponsored placements

- Slots: `search_top` and `substitute_suggestion`, at most one live placement per slot
  (overlapping active windows are refused). The label must contain "Sponsored".
- Search and compare return them in a separate `sponsored` array. They are chosen after
  ranking, are not stored in the compare cache, and are never part of `results` or `options`.
- The app shows them with a visible "Sponsored · Brand" label.
- `tests/test_affiliate.py::test_sponsorships_never_change_ranking` proves the ranked options
  are identical with and without live placements.
