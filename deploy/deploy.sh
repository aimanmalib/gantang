#!/usr/bin/env bash
# Release the API on the shared host.
#
#   bash deploy/deploy.sh            build the current commit, start it, check it from the public address; a failure returns to the last release
#   bash deploy/deploy.sh --status   what is running, what --undur would return to, and what the public address says
#   bash deploy/deploy.sh --undur    return to the previous release (its image is kept by the stopped container gantang-api-undur)
#
# Settings: deploy/deploy.conf. State: state/deploy/ (not in the repository).
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
STATE="$ROOT/state/deploy"
APP=gantang-api
HELD=$APP-undur
# shellcheck disable=SC1091
. "$ROOT/deploy/deploy.conf"
# shellcheck disable=SC1091
if [ -r "$STATE/host.conf" ]; then . "$STATE/host.conf"; fi

say() { printf '[deploy] %s\n' "$*"; }
die() { printf '[deploy] FAILED: %s\n' "$*" >&2; exit 1; }
recorded() { cat "$STATE/$1" 2>/dev/null || true; }
has_image() { [ -n "$1" ] && docker image inspect "$APP:$1" >/dev/null 2>&1; }

start() {  # $1 = commit
  say "starting $APP:$1"
  mkdir -p "$DATA_DIR" "$QUESTIONS_DIR"
  chmod 1733 "$QUESTIONS_DIR"   # the user of the container adds its file, which only that user can read; no one else can list the folder
  IMAGE_TAG="$1" DATA_DIR="$DATA_DIR" QUESTIONS_DIR="$QUESTIONS_DIR" docker compose -f "$ROOT/deploy/compose.yml" up -d --force-recreate >/dev/null 2>&1 || return 1
  local i health=none
  for ((i = 0; i < HEALTH_TRIES; i++)); do
    health=$(docker inspect -f '{{.State.Health.Status}}' "$APP" 2>/dev/null || echo none)
    [ "$health" != healthy ] || return 0
    [ "$health" != unhealthy ] || break
    sleep "$HEALTH_WAIT_S"
  done
  say "the container is $health"
  docker logs --tail 20 "$APP" >&2 || true
  return 1
}

route() {
  if [ "$(docker exec "$PROXY" cat "$ROUTE_FILE" 2>/dev/null || true)" != "$(cat "$ROOT/deploy/traefik.yaml")" ]; then
    docker cp "$ROOT/deploy/traefik.yaml" "$PROXY:$ROUTE_FILE" >/dev/null && say "route installed"
  fi
}

answers() {  # $1 = commit. The public address reports that commit and every path in CHECKS answers 200.
  local path
  curl -fsS --max-time 25 "https://$HOST/healthz" 2>/dev/null | grep -F "\"commit\":\"$1\"" >/dev/null || return 1
  for path in "${CHECKS[@]}"; do
    curl -fsS -o /dev/null --max-time 25 "https://$HOST$path" 2>/dev/null || { say "no 200 from ${path%%\?*}"; return 1; }
  done
}

public() {  # A new route or certificate takes a while, so one failure proves nothing.
  local i
  for ((i = 1; i <= TRIES; i++)); do
    if answers "$1"; then say "https://$HOST answers with $1 (try $i)"; return 0; fi
    [ "$i" = "$TRIES" ] || sleep "$WAIT_S"
  done
  say "https://$HOST did not answer with $1 in $TRIES tries"
  return 1
}

hold() {  # A stopped container keeps the image from being pruned.
  docker rm -f "$HELD" >/dev/null 2>&1 || true
  if has_image "$1"; then docker create --name "$HELD" --network none --label "entri=2027-telegraph-season-ii-hackathon-part-2" "$APP:$1" >/dev/null; fi
}

record() {  # $1 = running, $2 = previous, $3 = what happened
  printf '%s\n' "$1" >"$STATE/CURRENT"
  printf '%s\n' "$2" >"$STATE/PREVIOUS"
  printf '%s %s %s\n' "$(date -u +%FT%TZ)" "$3" "$1" >>"$STATE/HISTORY.log"
  hold "$2"
}

undo() {
  local now before
  now=$(recorded CURRENT) before=$(recorded PREVIOUS)
  has_image "$before" || die "there is no previous release to return to"
  if ! start "$before" || ! public "$before"; then die "$before does not answer either"; fi
  record "$before" "$now" undo
  say "returned from $now to $before"
}

release() {
  local commit now free
  cd "$ROOT"
  [ -z "$(git status --porcelain)" ] || die "the working tree has changes"
  commit=$(git rev-parse --short=12 HEAD)
  free=$(df -BG --output=avail / | tail -1 | tr -dc 0-9)
  [ "$free" -ge "$MIN_FREE_GB" ] || die "$free GB free, $MIN_FREE_GB needed"
  # A certificate request for a name that does not resolve fails and counts against the rate limit.
  [ -n "$(dig +short "$HOST" "@$RESOLVER")" ] || die "$HOST does not resolve"
  if [ ${#ALIAS_CHECK[@]} -gt 0 ]; then "${ALIAS_CHECK[@]}" >/dev/null || die "a container name on the shared network is in use"; fi

  context=$(mktemp -d)
  trap 'rm -rf "$context"' EXIT
  git archive HEAD | tar -x -C "$context"
  say "building $APP:$commit ($free GB free)"
  "${BUILD[@]}" -q -t "$APP:$commit" --label "git.sha=$commit" "$context" >/dev/null || die "the image was not built"

  now=$(recorded CURRENT)
  if start "$commit" && route && public "$commit"; then
    if [ "$now" = "$commit" ]; then now=$(recorded PREVIOUS); fi
    record "$commit" "$now" release
    say "live: $APP@$commit"
    return
  fi
  printf '%s failed %s\n' "$(date -u +%FT%TZ)" "$commit" >>"$STATE/HISTORY.log"
  local outcome="nothing earlier to return to"
  if [ "$now" != "$commit" ] && has_image "$now"; then
    outcome="$now does not answer either"
    if start "$now" && public "$now"; then outcome="$now is back"; fi
  fi
  if [ ${#NOTIFY[@]} -gt 0 ]; then "${NOTIFY[@]}" "gantang: release $commit failed, $outcome" || true; fi
  die "release $commit: $outcome"
}

status() {
  echo "running : $(recorded CURRENT)"
  echo "previous: $(recorded PREVIOUS)"
  echo "container: $(docker inspect -f '{{.Config.Image}} {{.State.Status}} {{.State.Health.Status}}' "$APP" 2>/dev/null || echo none)"
  echo "public  : $(curl -sS --max-time 25 "https://$HOST/healthz" 2>&1 | head -c 400)"
}

mkdir -p "$STATE"
case "${1:-}" in
  "") release ;;
  --status) status ;;
  --undur) undo ;;
  *) echo "usage: $0 [--status | --undur]" >&2; exit 2 ;;
esac
