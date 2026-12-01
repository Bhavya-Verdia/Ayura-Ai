#!/usr/bin/env bash
# ops/rollout.sh — replace the running app containers with freshly built images
# without taking the site down. Runs ON THE SERVER, in the compose directory,
# after `docker compose build api web worker`. Used by the deploy workflow and by
# deploy.sh, so there is one way to restart production.
#
# Why: every deploy used to run `up -d --force-recreate api web worker`. That
# stopped nginx and the api together, and nginx could not start again until the
# new api container existed (it resolved `api` once, at startup), so the site
# refused connections for ~25 s on every deploy.
#
# Now:
#   1. api  — a new container is started BESIDE the old one and must answer
#             /api/health. nginx is then pointed at it by name and reloaded
#             (graceful), and only after that is the old one stopped, gracefully,
#             so in-flight requests finish (client/nginx-api-upstream.conf).
#             If the new container never gets healthy it is removed and the
#             script fails — the old one keeps serving. A bad build no longer
#             means an outage.
#   2. web  — recreated only if its image or config changed, i.e. only when the
#             frontend changed. That swap is not covered: it drops about 1 s of
#             requests (3 failed probes in prod, PR #143; under 0.2 s locally).
#   3. worker — recreated (it has no traffic; scheduled jobs are its only work,
#             and two copies must never run at once, so it is not overlapped).
#
# The api service therefore has no container_name and no host port in
# docker-compose.yml: two copies of it exist for a few seconds.
set -euo pipefail

HEALTH_TIMEOUT="${ROLLOUT_HEALTH_TIMEOUT:-180}"   # seconds for the new api to get healthy
HANDOVER=3                                       # let new nginx workers take over after the reload
STOP_GRACE=30                                    # gunicorn's default graceful_timeout

log() { printf '[rollout %s] %s\n' "$(date -u +%H:%M:%S)" "$*"; }

running_api() { docker compose ps -q api 2>/dev/null | sed '/^$/d'; }

# ── 1. api ─────────────────────────────────────────────────────────────────
old_ids=$(running_api || true)
old_count=$(printf '%s\n' "$old_ids" | sed '/^$/d' | wc -l | tr -d ' ')
log "api: ${old_count} running; starting a new one beside it"

# --no-recreate leaves the running container(s) alone; scaling by one adds a
# container built from the new image.
docker compose up -d --no-deps --no-recreate --scale "api=$((old_count + 1))" api

new_id=""
for id in $(running_api); do
  if ! printf '%s\n' "$old_ids" | grep -qx "$id"; then new_id="$id"; fi
done
if [ -z "$new_id" ]; then
  log "ERROR: no new api container appeared"; exit 1
fi
log "api: new container $(docker inspect -f '{{.Name}}' "$new_id")"

# Ask the new container itself. Not through nginx: nginx would happily answer
# from the old one and prove nothing.
probe='import urllib.request,sys; urllib.request.urlopen("http://localhost:8000/api/health", timeout=4); sys.exit(0)'
deadline=$((SECONDS + HEALTH_TIMEOUT))
until docker exec "$new_id" python -c "$probe" >/dev/null 2>&1; do
  if [ "$(docker inspect -f '{{.State.Running}}' "$new_id" 2>/dev/null)" != "true" ] || [ $SECONDS -ge $deadline ]; then
    log "ERROR: new api never became healthy. Its last logs:"
    docker logs --tail 60 "$new_id" 2>&1 || true
    docker rm -f "$new_id" >/dev/null 2>&1 || true
    log "Removed it. The previous api is still serving; nothing else was changed."
    exit 1
  fi
  sleep 2
done
log "api: new container healthy after $((SECONDS))s"

# ── 2. web ─────────────────────────────────────────────────────────────────
# Before the old api goes: on the first rollout the running nginx still has
# the old api's address pinned, and only the new nginx config re-resolves.
log "web: applying (recreated only if the frontend changed)"
docker compose up -d --no-deps web

# Point nginx at the new container BY NAME, keep the service name as a backup,
# and reload. A reload is graceful: new nginx workers send every new request to
# the new api, and old workers finish what they have in flight, to whichever
# api they were talking to. Nothing waits on Docker's DNS noticing anything.
new_name=$(docker inspect -f '{{.Name}}' "$new_id" | sed 's#^/##')
log "web: pointing nginx at $new_name and reloading"
docker compose exec -T web sh -c "cat > /etc/nginx/conf.d/00-api-upstream.conf" <<CONF
# Written by ops/rollout.sh at $(date -u +%FT%TZ). The image's default is
# client/nginx-api-upstream.conf; a fresh nginx start goes back to it.
resolver 127.0.0.11 valid=2s ipv6=off;
upstream ayura_api {
    zone ayura_api 64k;
    server ${new_name}:8000 resolve;
    server api:8000 resolve backup;
}
CONF
docker compose exec -T web nginx -t -q
docker compose exec -T web nginx -s reload
sleep "$HANDOVER"

# ── 3. retire the old api ──────────────────────────────────────────────────
# Graceful: gunicorn stops accepting, finishes in-flight requests (including
# any an old nginx worker is still proxying), then exits.
for id in $old_ids; do
  log "api: stopping old container $(docker inspect -f '{{.Name}}' "$id" 2>/dev/null || echo "$id")"
  docker stop -t "$STOP_GRACE" "$id" >/dev/null
  docker rm "$id" >/dev/null
done
# Record the scale compose should now consider normal.
docker compose up -d --no-deps --no-recreate --scale api=1 api

# ── 4. worker ──────────────────────────────────────────────────────────────
log "worker: recreating"
docker compose up -d --no-deps worker

remaining=$(running_api | wc -l | tr -d ' ')
if [ "$remaining" != "1" ]; then
  log "ERROR: expected exactly one api container, found $remaining"; exit 1
fi
log "done"
