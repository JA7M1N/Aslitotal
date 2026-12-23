# Release checklist

Tracks: **internal testing → closed testing (beta cohort) → production staged rollout
10% → 50% → 100%.** Each step needs the previous step's gate. Crash-free users ≥ 99% (Play
Console Android vitals and Sentry, last 7 days or since the step started, minimum 3 days) is the
gate at every step.

## 0. Before the first build (one time)

- [ ] Play Console developer account (US$25), app created with package `in.aslitotal.app`.
- [ ] **Play App Signing** enrolled; the EAS upload key is the upload key (`eas credentials`).
- [ ] EAS project linked (`EAS_PROJECT_ID`), `appVersionSource: remote`, versionCode set to the
      latest uploaded value (`eas build:version:set`).
- [ ] Production server, domain, Cloudflare, `.env.prod` and GHCR access done
      (`infra/prod/README.md`); GitHub secrets `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`,
      `DEPLOY_KNOWN_HOSTS`; variable `PROD_API_BASE_URL`.
- [ ] Sentry projects (api, web, mobile) and DSNs set; uptime checks live
      (`docs/runbooks/monitoring.md`); `ALERT_WEBHOOK_URL` set and a test alert received.
- [ ] Grievance officer named and contact published; runbook contacts filled.
- [ ] Store listing, screenshots, Data safety and content rating entered (`docs/store/`).

## 1. Every release candidate

- [ ] `main` CI green; release notes written (GitHub release for the tag).
- [ ] Tag `vX.Y.Z` → Release workflow green: tests, images pushed, deploy with pre-migration
      backup, smoke test passed (or manual `deploy.sh` if deploy secrets are not set yet).
- [ ] Restore drill done this month (`infra/prod/restore.sh`), logged in monitoring.md.
- [ ] `eas build --platform android --profile production` → AAB; `API_BASE_URL` is production
      (check `expo config --type public` in the build log).
- [ ] Release build has no dev menu (no `expo-dev-client` in the production profile, `__DEV__`
      false) and R8 is on (`enableMinifyInReleaseBuilds`).
- [ ] Data safety review checklist signed (`docs/store/data-safety.md`).
- [ ] Dark-pattern self-audit still true (`docs/compliance/dark-pattern-self-audit.md`);
      `node scripts/check-dark-patterns.mjs` passes.
- [ ] Feature flags in the intended state (`GET /v1/admin/flags`): for v0.1.0
      `split_optimiser` on, `llm_fallback` off, `licensed_adapter` per contract, `b2b_api` off.

## 2. Internal testing

- [ ] `eas submit --platform android --profile production` (internal track, draft) or upload the AAB.
- [ ] Install from the internal track on at least two physical phones (one low-end, Android 10+).
- [ ] Walk through: onboarding → compare → deep link out → Fee X-ray → verification, against
      production. Outside-Bengaluru pincode shows "Not in your city yet" and Fee X-ray still works.
- [ ] Delete account works on the release build.
- [ ] Gate: no crash in Sentry from internal testers; all blockers closed.

## 3. Closed testing (beta cohort)

- [ ] Beta cohort (Bengaluru households) invited via the closed track email list.
- [ ] At least 7 days, ≥ 20 active testers (Play's requirement for new personal accounts:
      12+ testers for 14 days before production access; check the current rule).
- [ ] Accuracy dashboard: share of verified quotes within ₹10 is shown honestly in the app.
- [ ] Gate: crash-free ≥ 99%; no open P0/P1; feedback triaged.

## 4. Production (staged rollout)

**Hard gate before any production rollout:**

- [ ] **Legal opinion received and actions closed** (`docs/legal/brief-for-counsel.md`): privacy
      policy and terms reviewed and published without the DRAFT banner, platform name use,
      affiliate and sponsored disclosures, B2B data terms, DPDP notices and consents.

Rollout:

- [ ] 10%: hold ≥ 2 days. Gate: crash-free ≥ 99%, ANR rate under Play's bad-behaviour threshold,
      `api_5xx_rate` and `compare_p95_ms` alerts quiet.
- [ ] 50%: hold ≥ 2 days. Same gate.
- [ ] 100%.

Halt the rollout in Play Console immediately if a gate fails; fix forward with a new versionCode.
Server-side issues: roll back with `TAG=<previous> docker compose up -d --no-deps api worker web`
or flip a feature flag.
