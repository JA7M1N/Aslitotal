# Wrong fee rule published

**Signals:** `fee_drift_alerts` alert, verification error spike for one platform/city in the
accuracy dashboard, or user reports ("app said ₹X, checkout was ₹Y").

## Steps

1. **Size it.** Admin console → Accuracy: which platform, city and time band; how many quotes
   since the rule's `effective_from`. Open the drift alert to see example verifications.
2. **Roll back (minutes, not hours).** Admin console → Fee rules → the active rule set →
   *Rollback* (`POST /v1/admin/fee-rules/<id>/rollback`). Versions are immutable, so this publishes
   a new version carrying the previous config, retires the bad one, writes an audit entry and
   refreshes the active-rules cache, so the next compare uses the previous config. Compare
   responses carry `rule_versions`, so affected quotes stay traceable.
3. **Verify.** Run a compare for an affected pincode and check the explanation lines show the
   previous version. Re-run the simulate endpoint against recent verifications for the old rule.
4. **Fix forward.** Create a new draft with the correction, simulate it against the last 30 days
   of verifications (`POST /v1/admin/fee-rules/<id>/simulate`), get a second editor to review the
   simulated error, then publish.
5. **Users.** Totals are always shown as estimates with a range, so no user notice is needed for
   small errors. If the error was large (over ₹20 on typical carts) for more than a day, add a
   short note to the in-app "what changed" banner.
6. **Resolve** the drift alert and log the incident.

## Prevent

- Make a simulate run part of every publish review (the console does not enforce it yet).
- Rules come from checkout-verified observations, never from guesses.
