#!/usr/bin/env bash
# deploy.sh — BREAK-GLASS deploy to the DigitalOcean production server.
#
# Deploys normally happen in GitHub Actions on push to main
# (.github/workflows/deploy.yml), gated on CI. This script exists for when
# Actions is unavailable, and it refuses to run without --break-glass.
#
# The guard is not ceremony. Running this while a push-triggered deploy is in
# flight puts two deployers on one droplet: both run `docker compose rm -fs`
# then `up -d` (as both did then), Docker renamed the loser's container, the
# next run fails with "container name is already in use", and on 2026-08-14 it
# ended with api, web and worker removed and nothing started. The habit that
# caused it was reflexive — push, then immediately run this.
#
# Usage:  ./deploy.sh --break-glass              (full build + restart)
#         ./deploy.sh --break-glass --no-build   (restart containers only)
set -euo pipefail

if [[ "${1:-}" != "--break-glass" && "${ALLOW_MANUAL_DEPLOY:-}" != "1" ]]; then
  cat <<'MSG'
Deploys run in GitHub Actions on push to main.

  watch a run     gh run watch
  deploy manually gh workflow run "Ayura AI Deploy"
  recent runs     gh run list --workflow="Ayura AI Deploy" --limit 5

To deploy from here anyway, FIRST confirm no run is in flight, then:

  ./deploy.sh --break-glass
MSG
  exit 1
fi
[[ "${1:-}" == "--break-glass" ]] && shift

SERVER="root@34.14.208.155"
REMOTE_DIR="/opt/ayuraai"
BRANCH=$(git rev-parse --abbrev-ref HEAD)
COMMIT=$(git rev-parse --short HEAD)

echo "▶ Deploying branch '$BRANCH' @ $COMMIT to $SERVER"

# ── 1. Sync files ────────────────────────────────────────────────────────────
echo "▶ Syncing files..."
# .env IS the production .env and must sync. .env.local must NOT: it is a local
# override that blanks the observability keys, and prod has no business carrying
# a file whose whole purpose is to switch reporting off.
rsync -az --delete \
  --exclude='.git' \
  --exclude='.env.local' \
  --exclude='client/node_modules' \
  --exclude='server/venv' \
  --exclude='server/data/chromadb' \
  --exclude='server/__pycache__' \
  --exclude='server/.pytest_cache' \
  --exclude='**/__pycache__' \
  --exclude='*.pyc' \
  ./ "$SERVER:$REMOTE_DIR/"

if [[ "${1:-}" == "--no-build" ]]; then
  echo "▶ Skipping build (--no-build). Restarting containers..."
  # Same images, fresh containers, no downtime.
  ssh "$SERVER" "cd $REMOTE_DIR && bash ops/rollout.sh"
  echo "✅ Restarted. No rebuild."
  exit 0
fi

# ── 2. Build & restart ───────────────────────────────────────────────────────
echo "▶ Building containers on server..."
# `bash -o pipefail`, not a bare pipeline: ssh reports the exit status of the
# LAST command in the remote pipeline, so `docker compose build | tail` returned
# tail's 0 even when the build failed. This script's own `set -e` then saw
# success, went on to recreate the containers from the PREVIOUS images, and
# printed "✅ Deploy complete" over a deploy that had shipped nothing. The health
# check did not catch it either: it only probes /api/health, which the stale api
# image answers perfectly well.
# tail -40 because -6 truncated the actual compiler/bundler error to the frame
# around it, leaving only "did not complete successfully: exit code: 1".
ssh "$SERVER" "cd $REMOTE_DIR && bash -o pipefail -c 'docker compose build --no-cache api web worker 2>&1 | tail -40'"

echo "▶ Restarting services (ops/rollout.sh: new api beside the old, no downtime)..."
# This used to `rm -fs` the containers and `up -d` them again, with a retry for
# the races that caused (2026-08-14: nothing left running). The rollout never
# removes a container until its replacement is healthy, and a replacement that
# fails leaves the old one serving. Same script as the Actions deploy.
if ! ssh "$SERVER" "cd $REMOTE_DIR && bash ops/rollout.sh"; then
  echo "❌ Rollout failed. If it says the previous api is still serving, the site is up"
  echo "   on the old build. Otherwise check: ssh $SERVER 'cd $REMOTE_DIR && docker compose ps'"
  exit 1
fi

# ── 3. Health check ──────────────────────────────────────────────────────────
echo "▶ Waiting for API to come up..."
sleep 12
STATUS=$(curl -sf -H "Host: ayuraai.in" https://ayuraai.in/api/health | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('status','unknown'))" 2>/dev/null || echo "unreachable")

if [[ "$STATUS" == "healthy" ]]; then
  echo "✅ Deploy complete — https://ayuraai.in is healthy ($BRANCH @ $COMMIT)"
else
  echo "⚠️  Deploy finished but health check returned: $STATUS"
  echo "    Check logs: ssh $SERVER 'docker compose -f $REMOTE_DIR/docker-compose.yml logs api --tail=30'"
  exit 1
fi
