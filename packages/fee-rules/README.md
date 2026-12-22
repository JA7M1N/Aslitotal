# fee-rules

Versioned JSON fee configs per platform, validated by `fee_rules.schema.json` (JSON Schema 2020-12).

- `configs/<platform>/<version>.json`, version `YYYY-MM-DD.N`. Money in integer paise, times in IST.
- A version is immutable once active: change fees by adding a new version file (or a new draft in
  the admin API) and publishing it. Publishing retires the previous active set for the same scope.
- Seed values (2026-11-15.1) are **indicative** and must be verified before launch. Fields with
  `"assumed": true` are guesses where the platform does not publish the amount.
- Try a config: `cd packages/core && uv run python -m asli_core.fees.cli --platform blinkit --subtotal 8900 --time 23:30 --pincode 560034`
