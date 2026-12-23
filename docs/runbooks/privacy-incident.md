# Privacy incident

Covers: personal data exposed (bucket, logs, error reports, B2B export), screenshots kept past
7 days, data shared beyond consent, a lost device or credential with access to production, or a
user complaint about data handling.

## Contacts (fill before launch)

| Role | Name | Contact |
|---|---|---|
| Incident lead (founder) | _TBD_ | _TBD_ |
| Grievance officer (DPDP / IT Rules) | _TBD_ | grievance@aslitotal.example |
| Legal counsel | _TBD_ | _TBD_ |
| Hosting / cloud support | VPS provider, object storage provider | support portals |
| CERT-In (cyber incidents, report within 6 hours) | — | incident@cert-in.org.in |
| Data Protection Board (personal data breach, per DPDP Rules) | — | as notified under the Rules |

## First hour

1. **Contain.** Revoke the exposed thing: rotate keys (`.env.prod`, then `docker compose up -d`),
   revoke B2B keys (admin console), make the bucket private, disable the affected endpoint with a
   feature flag or by stopping the worker job. Preserve evidence: copy relevant logs before
   rotation, do not delete the audit log.
2. **Open an incident record** in the incident log with a timeline in IST.
3. **Assess.** What data (screenshots, pincodes, carts, push tokens), whose (count of users),
   since when, and whether it left our systems. Check `audit_log`, Caddy access logs, bucket
   access logs, Sentry events.

## Within 6 hours

4. If it is a cyber security incident covered by the CERT-In directions (for example a data
   breach or unauthorised access), report to CERT-In.
5. Brief counsel. Decide on notification to the Data Protection Board and to affected users as
   required by the DPDP Act and Rules in force at the time; counsel confirms the current timelines.

## Then

6. **Notify users** where required: plain language, what happened, what data, what we did, what
   they can do (delete account in Profile → Privacy, export data).
7. **Fix the root cause**; add a test or check that would have caught it (for retention issues:
   the retention job heartbeat alert and bucket lifecycle rule).
8. **Post-incident review** within 5 working days; track follow-ups to closure.

## Over-retention specifically

- Run the retention job now: `docker compose exec worker python -m worker.enqueue run_retention`.
- Confirm with the bucket listing that `screenshots/` holds nothing older than 7 days, and that the
  lifecycle rule exists (`infra/prod/README.md`).
