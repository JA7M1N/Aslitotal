# Production deployment

One VPS in an Indian region (Mumbai or Hyderabad; 4 vCPU / 8 GB to start) runs the whole stack
with Docker Compose. Cloudflare fronts DNS and proxies traffic; Caddy terminates TLS with
automatic certificates. Images are built by CI and pushed to GHCR, one tag per release.

```
Cloudflare (DNS + proxy, SSL "Full (strict)")
   └── VPS :443  Caddy ──► api:8000 (FastAPI)      api.<domain>
                      └──► web:3000 (Next.js)      <domain>
                 worker (arq crons + jobs)
                 postgres 16 + pgvector  (volume pgdata, nightly pg_dump)
                 redis 7 (AOF on)
   S3-compatible bucket in ap-south-1 for screenshots (lifecycle rule below)
```

## Files

| File | Purpose |
|---|---|
| `docker-compose.yml` | Production services, images pulled by `TAG` |
| `Caddyfile` | TLS, security headers, reverse proxy, Cloudflare client IPs |
| `.env.example` → `.env` | Compose variables: `DOMAIN`, `ACME_EMAIL`, `TAG`, `REGISTRY`, `BACKUP_DIR` |
| `.env.prod.example` → `.env.prod` | App secrets and settings (chmod 600, never committed) |
| `deploy.sh <tag>` | Backup, migrate, roll out, smoke test, roll back on failure |
| `smoke.sh` | Health, launch config, one anonymous compare, web footer check |
| `backup.sh` / `restore.sh` | Nightly `pg_dump -Fc`, 14-day local retention, optional S3 copy; restore drill |

## First-time server setup

1. Create the VPS (Ubuntu 24.04 LTS), add your SSH key, enable the firewall (22, 80, 443 only),
   and install Docker Engine with the compose plugin.
2. Create a deploy user in the `docker` group. Its SSH key goes in the GitHub secret `DEPLOY_SSH_KEY`.
3. `git clone https://github.com/JA7M1N/aslitotal /opt/aslitotal` (only `infra/prod` is used on the server).
4. `cd /opt/aslitotal/infra/prod && cp .env.example .env && cp .env.prod.example .env.prod`,
   fill both, `chmod 600 .env.prod`.
5. Cloudflare: A records for `<domain>`, `www`, `api` → VPS IP, proxied. SSL/TLS mode "Full (strict)".
6. If GHCR packages are private: `docker login ghcr.io` with a read-only token.
7. First deploy: `./deploy.sh v0.1.0`, then seed reference data once:
   `docker compose run --rm api python -m app.db.seed`.
8. Create the first admin: `docker compose run --rm api python -m app.admin.create_user --email you@x --role admin`.
9. Host cron for backups: `30 20 * * * /opt/aslitotal/infra/prod/backup.sh >> /var/log/aslitotal-backup.log 2>&1`.

## Object storage lifecycle

Screenshots must be gone within 7 days even if the retention job is down. Set a bucket lifecycle
rule as a second line of defence:

```json
{"Rules": [
  {"ID": "screenshots-7d", "Filter": {"Prefix": "screenshots/"}, "Status": "Enabled", "Expiration": {"Days": 7}},
  {"ID": "user-exports-7d", "Filter": {"Prefix": "user-exports/"}, "Status": "Enabled", "Expiration": {"Days": 7}}
]}
```

`aws s3api put-bucket-lifecycle-configuration --bucket <bucket> --lifecycle-configuration file://lifecycle.json`

Block all public access on the bucket; the app only hands out short-lived presigned URLs.

## Backups and restore drill

`backup.sh` writes `aslitotal-<label>-<UTC stamp>.dump` plus a `.sha256`, keeps 14 days locally
and copies off-box when `BACKUP_S3_URI` is set. Run a restore drill monthly:

```bash
./restore.sh /var/backups/aslitotal/<latest>.dump        # restores into aslitotal_restore
```

It checks the checksum, restores into a scratch database and prints the Alembic revision and row
counts. Record the drill date in `docs/runbooks/monitoring.md`.

## Rollback

`deploy.sh` rolls app containers back to the previous tag automatically when the smoke test fails.
Manual rollback: `TAG=<previous> docker compose up -d --no-deps api worker web`. Migrations are
expand-then-contract, so the previous release keeps working on the newer schema; if not, restore
the `pre-<tag>` backup as printed by `deploy.sh`.
