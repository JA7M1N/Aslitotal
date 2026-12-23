#!/usr/bin/env bash
# Zero-surprise deploy of one release tag on the VPS:
#   1. pull images  2. pre-migration backup  3. alembic upgrade  4. roll out api/worker/web
#   5. smoke test   6. on failure: roll back to the previous tag (and say how to restore the DB)
# Usage (on the server, from /opt/aslitotal/infra/prod):  ./deploy.sh v0.1.0
# Called by .github/workflows/release.yml over SSH.
set -euo pipefail
cd "$(dirname "$0")"
TAG=${1:?usage: deploy.sh <tag>}
COMPOSE="docker compose -f docker-compose.yml"
STATE=.deployed_tag
PREV=$(cat "$STATE" 2>/dev/null || echo "")
set -a; . ./.env; set +a
API_URL=${API_URL:-https://api.$DOMAIN}
WEB_URL=${WEB_URL:-https://$DOMAIN}

echo "==> deploying $TAG (previous: ${PREV:-none})"
TAG=$TAG $COMPOSE pull api worker web
TAG=$TAG $COMPOSE up -d postgres redis caddy

echo "==> pre-migration backup"
backup=$(COMPOSE="$COMPOSE" ./backup.sh "pre-$TAG" | tail -1)

echo "==> migrations"
TAG=$TAG $COMPOSE run --rm --no-deps api alembic upgrade head

echo "==> roll out"
TAG=$TAG $COMPOSE up -d --no-deps api worker web
sleep 10

if API_URL=$API_URL WEB_URL=$WEB_URL ./smoke.sh; then
  echo "$TAG" > "$STATE"
  echo "==> $TAG is live"
  exit 0
fi

echo "!!! smoke test failed for $TAG"
if [ -n "$PREV" ]; then
  echo "==> rolling app containers back to $PREV"
  TAG=$PREV $COMPOSE up -d --no-deps api worker web
  echo "Migrations are written to be backward compatible (expand, then contract in a later release)."
  echo "If $TAG's migration broke $PREV, restore the pre-deploy backup:"
  echo "  docker compose stop api worker && CONFIRM_PRODUCTION_RESTORE=yes ./restore.sh $backup aslitotal"
fi
exit 1
