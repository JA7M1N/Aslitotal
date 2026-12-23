# Screenshot plan

Phone screenshots, 1080×1920 (9:16), 8 frames, en-IN. Captured from a production build against
seeded demo data on a Bengaluru pincode. Caption band at the top, plain text, brand colours.

Rules: no platform logos or app icons; platform names appear only as plain text inside our own
UI; no real user data (use the seeded demo household); no savings claims in captions beyond what
the screen shows; every frame showing a total shows it as a range or "estimated".

| # | Screen | Caption |
|---|---|---|
| 1 | Compare results, single-app ranking with ranges | "See the full cart total, fees included" |
| 2 | Option expanded: fee breakdown and explanation lines | "Every fee, explained" |
| 3 | Split suggestion (2 apps) with the difference | "Know when splitting your cart costs less" |
| 4 | Fee X-ray result from a demo checkout screenshot | "Fee X-ray: understand your own checkout" |
| 5 | On-device redaction preview (blurred name/address/phone) | "Personal details blurred on your phone" |
| 6 | Accuracy badge and "how we measure" sheet | "Estimates with measured accuracy" |
| 7 | Household savings tracker | "Track the fees you can avoid" |
| 8 | Privacy screen (export, delete, consents) | "Your data, your controls" |

Feature graphic (1024×500): app name, tagline "Real cart totals, fees included", phone mock with
frame 1. No platform names on the feature graphic.

Checklist before upload: run `scripts/check-dark-patterns.mjs`, check each frame shows the
"Not affiliated with any platform" line where the screen has it, and have a second person review
for logos.
