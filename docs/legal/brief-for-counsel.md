> **DRAFT – requires review by Indian counsel before publication.** Internal working document.

# Brief for counsel

This brief lists the questions on which we need an Indian legal opinion before launch. Code
references are to the AsliTotal monorepo.

## 1. The product

A consumer Android app (and website) that estimates full landed cart totals across Indian
quick-commerce platforms by pincode and recommends the cheapest app or two-app split; a "Fee
X-ray" that reads a user's own checkout screenshot; a household savings tracker; and a B2B data
product selling aggregated, consented price, availability and fee statistics to brands.

## 2. Data sources and their flags

Every external source is an adapter with compliance flags in `data_source_flags`:
`tos_reviewed`, `legal_opinion_ref`, `max_rps`, `allowed_uses` (`consumer`, `b2b`), `enabled`.
The adapter runner refuses to run an adapter whose flags fail (ADR 0001).

| Source | Status | Notes |
|---|---|---|
| User-contributed screenshots / shared text | Live | With `contribute_prices` consent; PII redacted on device |
| Licensed data providers | Interface built, none contracted | Need contract review; `b2b` use only if licence allows |
| Public fee help pages (manual transcription into fee rules) | Live | Facts only, with source note; no automated collection |
| Mock adapter | Development only | Never used in production B2B data |

**We do not** log into platforms, use user credentials/cookies/OTPs, bypass captchas or bot
protection, rotate proxies, or automate other apps via accessibility services.

_Questions:_ (a) Is manual transcription of fee rules from public help pages permissible, and
what attribution is appropriate? (b) What licence terms must a provider grant for consumer and B2B
use?

## 3. What is stored

Facts only: product identity, pack size, price, MRP, availability, fee amounts, observed time,
source and confidence. No platform images or long descriptions. Personal data: device or Google
id, pincode and rounded location, carts, consent records, push token. See `docs/retention.md`.

_Question:_ Are we a Data Fiduciary for all of this; do any processors require specific DPDP
clauses; is cross-border transfer (error reporting, analytics) acceptable under the notified
rules?

## 4. Screenshots policy

Screenshots are the user's own checkout pages, uploaded by choice. On-device redaction of phone
numbers, names, addresses and order ids before upload; images deleted within 7 days; raw OCR text
within 30 days; parsed facts kept.

_Questions:_ (a) Do screenshots of a platform's UI raise copyright or database-right issues when
only facts are extracted and the image deleted? (b) Is the consent text adequate under DPDP
s.6 (free, specific, informed, unconditional, unambiguous)?

## 5. B2B resale

Aggregated statistics per product × platform × pincode cluster × day, from (a) contributions by
users with a separate `b2b_aggregate` consent and (b) licensed data whose licence permits B2B use.
Cells with fewer than 5 distinct contributors are suppressed. No personal data is sold
(`docs/b2b-data-policy.md`).

_Questions:_ (a) Is the aggregate output "personal data" under DPDP at this suppression level?
(b) Is a separate consent required, and is our withdrawal behaviour (exclusion from future builds)
sufficient? (c) Any restriction on selling price observations of a platform's listings to brands
(contract, competition law, database rights)?

## 6. Trademark use

Platform names appear as plain text to identify the service compared; no logos, no colours
imitating their brands; "Not affiliated with any platform" on every screen that compares.

_Question:_ Is this nominative/descriptive use safe under the Trade Marks Act, 1999 s.30, and in
app-store listings and ads?

## 7. Comparative claims

The app says "cheapest" for an estimated total with a range and confidence, publishes its
accuracy, and labels estimates as such. Savings claims compare against options shown at the time.

_Questions:_ (a) Do these claims meet the Consumer Protection Act, 2019 and the CCPA's
misleading-advertisement guidelines (2022)? (b) Disclaimers required for comparative advertising
naming competitors?

## 8. Affiliate and sponsored content

Affiliate links (Cuelinks, EarnKaro) with a disclosure on results and on the web; sponsored
product cards always labelled "Sponsored" and excluded from ranking. Web affiliate links use
`rel="sponsored nofollow"`.

_Question:_ Are the disclosures sufficient under the CCPA endorsement guidelines and ASCI code?

## 9. E-Commerce rules

_Question:_ Does AsliTotal fall within "e-commerce entity" under the Consumer Protection
(E-Commerce) Rules, 2020, and how does the E-Commerce (Amendment) Rules 2026 (effective 1 January
2027) apply, including any grievance officer, display, ranking-parameter or country-of-origin
obligations, given we neither sell nor take orders?

## 10. IT Act s.43 risk

_Questions:_ (a) Could any data collection be characterised as unauthorised access or
downloading/extraction of data from a computer system under s.43(a)/(b) of the Information
Technology Act, 2000 (and s.66)? We collect only user-supplied screenshots, licensed data and
manually transcribed public pages. (b) Does following a platform's robots.txt/ToS matter for
manual transcription? (c) Intermediary status and due-diligence obligations under the IT Rules,
2021 for user uploads?

## 11. Dark patterns

Self-audit against the 13 patterns in the CCPA Guidelines for Prevention and Regulation of Dark
Patterns, 2023: `docs/compliance/dark-pattern-self-audit.md`. A CI heuristic blocks countdown
timers and pre-checked paid add-ons.

_Question:_ Anything further to do before launch?
