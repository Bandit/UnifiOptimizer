#!/usr/bin/env bash
# Local development: run the app from this checkout, with live reload.
#
#   scripts/dev.sh up       build and start; then open http://localhost:5180
#   scripts/dev.sh logs     follow the daemon's log (`logs web` for the web server)
#   scripts/dev.sh down     stop (keeps the database and your controller setup)
#   scripts/dev.sh reset    stop and delete the database and setup
#
# Two containers, plain `docker run` (no Compose needed):
#
# - unifioptimizer-dev: the daemon on 8766, running the netadmin/ source mounted
#   read-only from this checkout. It restarts within seconds of a .py change.
#   Its database and the controller credentials you enter on the setup page live
#   in a Docker volume, never in the repo tree. The first event catch-up backfills
#   the controller's whole event history, so real data shows up within minutes.
# - unifioptimizer-dev-web: the Vite dev server on 5180 (UO_DEV_WEB_PORT to
#   change it; 5173, Vite's default, is often taken by another project), sharing the daemon's
#   network so vite.config.ts's /api proxy (localhost:8766) reaches it unchanged.
#   UI edits under web/src show up instantly.
#
# This is a second, separate install: it polls the controller read-only alongside
# any other install and shares none of its state.
set -euo pipefail

cd "$(dirname "$0")/.."

API=unifioptimizer-dev
WEB=unifioptimizer-dev-web
IMAGE=unifioptimizer:dev
DATA=unifioptimizer-dev-data
MODULES=unifioptimizer-dev-node-modules
NODE_IMAGE=node:22-slim
WEB_PORT="${UO_DEV_WEB_PORT:-5180}"

stop() {
  docker rm -f "$WEB" "$API" >/dev/null 2>&1 || true
}

up() {
  echo "Building the app image..."
  docker build -q -f Dockerfile.netadmin -t "$IMAGE" . >/dev/null
  docker volume create "$DATA" >/dev/null
  docker volume create "$MODULES" >/dev/null
  # node_modules is written as you, not root, so nothing root-owned lands in web/;
  # the mount point is made first for the same reason (Docker would make it as root).
  mkdir -p web/node_modules
  docker run --rm -v "$MODULES:/m" "$NODE_IMAGE" chown "$(id -u):$(id -g)" /m
  stop

  docker run -d --name "$API" -w /app \
    -e NETADMIN_DATA_DIR=/app/data \
    -v "$PWD/netadmin:/app/netadmin:ro" \
    -v "$DATA:/app/data" \
    -p 127.0.0.1:8766:8766 \
    -p "127.0.0.1:$WEB_PORT:$WEB_PORT" \
    "$IMAGE" \
    watchfiles --filter python \
    "python -m netadmin.cli daemon --host 0.0.0.0 --port 8766" /app/netadmin >/dev/null

  docker run -d --name "$WEB" --network "container:$API" -w /web \
    -u "$(id -u):$(id -g)" -e HOME=/tmp \
    -v "$PWD/web:/web" \
    -v "$MODULES:/web/node_modules" \
    "$NODE_IMAGE" \
    sh -c "npm ci --no-audit --no-fund && exec npx vite --host 0.0.0.0 --port $WEB_PORT --strictPort" >/dev/null

  echo "Waiting for the daemon and the web dev server..."
  for _ in $(seq 1 90); do
    if curl -fsS -o /dev/null http://127.0.0.1:8766/api/health 2>/dev/null &&
      curl -fsS -o /dev/null "http://127.0.0.1:$WEB_PORT/" 2>/dev/null; then
      echo "Ready: open http://localhost:$WEB_PORT"
      return 0
    fi
    sleep 2
  done
  echo "Not up after 3 minutes; see: scripts/dev.sh logs (or: scripts/dev.sh logs web)" >&2
  return 1
}

case "${1:-up}" in
  up) up ;;
  down) stop ;;
  logs) docker logs -f "$([ "${2:-}" = web ] && echo "$WEB" || echo "$API")" ;;
  reset)
    stop
    docker volume rm "$DATA" >/dev/null 2>&1 || true
    echo "Stopped; the dev database and controller setup are deleted."
    ;;
  *)
    echo "usage: scripts/dev.sh [up|logs [web]|down|reset]" >&2
    exit 2
    ;;
esac
