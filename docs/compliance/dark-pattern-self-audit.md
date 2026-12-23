# Dark-pattern self-audit

> **DRAFT – requires review by Indian counsel before publication.** Internal compliance record.

Checked against the 13 patterns in the CCPA **Guidelines for Prevention and Regulation of Dark
Patterns, 2023** (Annexure 1). Audit date: 23 December 2026, build `main` after Prompt 19.
Auditor: engineering (self-audit); to be re-run before each Play Store release.

**Status key:** ✅ Not present · ⚠️ Watch (present in a form we believe compliant, re-check) ·
❌ Present (must fix before release).

**Evidence:** each row cites the code and the automated test that pins the behaviour.
Screenshots of each screen are to be captured on a release build and stored under
`docs/compliance/screenshots/<release>/` before submission; the "Screens" column lists what to
capture. They were not captured in this run: this audit was done from code and tests.

## Screens walked

| App (Android) | Web |
|---|---|
| Welcome, Location, Memberships (onboarding) | Home |
| Compare: search, product detail, cart | QC Fee Index `/fee-index/[city]` |
| Results (single + split options, sponsored card, open-in-app) | B2B dashboard `/b2b` |
| Fee X-ray: intake, shared text, result; contribute review | Legal pages `/privacy`, `/terms`, `/disclosures` |
| Verify thanks, Your verifications | Admin console `/admin/*` (staff only) |
| Savings, How we calculate savings, Household join | |
| Profile, Privacy & your data | |

## Results

| # | Pattern (CCPA 2023) | Status | Screens | Evidence |
|---|---|---|---|---|
| 1 | **False urgency**: stating or implying scarcity or urgency to push a purchase | ✅ | Results, Search, Cart | No timers, stock counters or "ends in" copy anywhere. The CI lint `scripts/check-dark-patterns.mjs` fails on countdowns and urgency copy (`scripts/check-dark-patterns.test.mjs`). Freshness is shown as "observed N min ago", never as a deadline. |
| 2 | **Basket sneaking**: adding items or charges without consent | ✅ | Cart, Results | We sell nothing and add no items. Sponsored suggestions need an explicit "Add" tap (`SponsoredCard`, `__tests__/sponsored.test.tsx`). The CI lint fails on pre-selected paid add-ons (tips, memberships, insurance, donations). Totals list every fee line. |
| 3 | **Confirm shaming**: guilt or ridicule to steer a choice | ✅ | Privacy & your data, Welcome, Nudge | Neutral labels: "Delete account" / "Keep account", "Not now", "Dismiss" (`src/i18n/en.json`; `__tests__/privacy.test.tsx` covers the delete confirmation). |
| 4 | **Forced action**: requiring an unrelated action to get what was asked for | ✅ | Welcome, Compare, Fee X-ray | Sign-in is optional ("Continue without account"). Comparing needs only a pincode. Sharing prices with others is optional and separate from reading your own screenshot (`ContributeReview`; consents default off). |
| 5 | **Subscription trap**: hard to cancel a paid subscription | ✅ (n/a) | Profile | No consumer paid subscription exists. Memberships are recorded only to compute fees and can be edited any time. Account deletion is one confirmation in-app (`DELETE /v1/me`). |
| 6 | **Interface interference**: design that hides or obscures information | ⚠️ | Results | Total, range and confidence are shown for every option; missing items are flagged; sponsored cards are distinct and labelled. Watch: contrast and size of the range text on small screens (re-check with release screenshots). |
| 7 | **Bait and switch**: advertising one outcome and delivering another | ✅ | Results, Open in app | "Open in app" goes to the app the option names; totals are labelled estimates with min/expected/max and published accuracy (Disclosures). Ranking is by total only (sponsored isolation tests in `services/api/tests/test_affiliate.py`). |
| 8 | **Drip pricing**: revealing charges late | ✅ | Results, Fee X-ray | The product exists to show the full landed total up front, fee by fee, including surge, late-night fees and minimum-order effects. |
| 9 | **Disguised advertisement**: ads posing as content | ✅ | Search, Cart, Results, Web | Every sponsored component renders "Sponsored" (`__tests__/adLabelling.test.tsx`: snapshots plus a source scan; the API rejects labels without "Sponsored"). Affiliate disclosure on results and in the web footer. Web affiliate links use `rel="sponsored nofollow"` (`AffiliateLink`, CI lint). |
| 10 | **Nagging**: repeated, persistent interruptions | ✅ | Return nudge, Notifications | The checkout-verification nudge shows at most once per click-out, within 2 hours (`__tests__/returnNudge.test.tsx`). Price alerts notify once per drop; the monthly report once a month; notifications need OS permission. |
| 11 | **Trick question**: confusing wording to mislead a choice | ✅ | Consents, Onboarding | Each consent is a single, positively worded opt-in switch with a plain-language explanation and version (`docs/consent/*.md`, `PrivacyScreen`). No double negatives. |
| 12 | **SaaS billing**: recurring charges without clear disclosure | ✅ (n/a) | B2B dashboard | No consumer billing. B2B plans are contracted offline; the dashboard shows plan limits and usage (`/b2b`). |
| 13 | **Rogue malicious practices**: malware, ransomware, deceptive installs | ✅ | Whole app | No accessibility-service automation, no control of other apps, no credential capture (CLAUDE.md compliance rules; adapters gated by `data_source_flags`). Lockfiles for all dependencies; Play Protect and dependency audit per release. |

## Automated guards

- `scripts/check-dark-patterns.mjs` (CI, mobile job) flags countdowns and urgency copy, pre-selected
  paid add-ons, and affiliate `<a>` tags without `rel="sponsored"`. **It is a heuristic** (a grep,
  not proof). A line can be accepted with a `dark-pattern-ok: <reason>` comment, which reviewers
  must check.
- `__tests__/adLabelling.test.tsx` snapshots every sponsored component with its label and checks
  that any screen rendering sponsored data uses `SponsoredCard`.
- API: sponsored placements cannot be created without "Sponsored" in the label and never enter the
  ranking (`services/api/tests/test_affiliate.py`).

## Open actions before release

1. Capture release screenshots for each screen above and attach them here.
2. Re-check item 6 (contrast and size of range text) on a small device.
3. Have counsel review this record with the brief (`docs/legal/brief-for-counsel.md`).
