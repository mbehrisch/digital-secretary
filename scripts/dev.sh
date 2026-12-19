#!/usr/bin/env bash
# Run backend (:8000) and frontend (:5173) together for local development.
# Other ports: DEV_API_PORT=8001 DEV_WEB_PORT=5174 make dev
# Refuses to start if either port is taken or Neo4j is down. Not ready until the
# API is healthy through the Vite proxy, else stops both. Stops both when either exits
# or on Ctrl-C.
set -euo pipefail
cd "$(dirname "$0")/.."

api=${DEV_API_PORT:-8000}
web=${DEV_WEB_PORT:-5173}
export DEV_API_PORT=$api DEV_WEB_PORT=$web  # read by vite.config.ts

port_busy() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

for port in "$api" "$web"; do
  if port_busy "$port"; then
    echo "port $port is already in use; stop whatever holds it, or pick other ports" >&2
    echo "(DEV_API_PORT=8001 DEV_WEB_PORT=5174 make dev). Held by:" >&2
    (ss -ltnp "sport = :$port" 2>/dev/null || lsof -nP -iTCP:"$port" -sTCP:LISTEN 2>/dev/null) | sed 's/^/  /' >&2
    docker ps --filter "publish=$port" --format '  docker container {{.Names}}' 2>/dev/null | cat >&2 || true
    exit 1
  fi
done

if [[ ! -f backend/.env.dev ]]; then
  cp backend/.env.dev.example backend/.env.dev
  echo "created backend/.env.dev from the example" >&2
fi
set -a; source backend/.env.dev; set +a
export SECRETARY_DEV_ORIGIN="http://localhost:$web"  # passkeys need the exact address

if [[ "${SECRETARY_STORE:-}" == neo4j ]] && ! port_busy 7687; then
  echo "Neo4j is not running on :7687; start it with:" >&2
  echo "  docker compose -f deploy/docker-compose.dev.yml up -d" >&2
  exit 1
fi

# Each server gets its own process group (set -m), so stopping it takes down
# everything it started: uv, the uvicorn reloader and worker, npm, vite.
set -m
(cd backend && exec uv run uvicorn app.main:app --reload --port "$api") </dev/null &
backend=$!
(cd frontend && exec npm run dev) </dev/null &
frontend=$!
# The reader and the intake sources. Without an API key it uses the fake model,
# which reads nothing but lets the Inbox be tried end to end. It needs Neo4j:
# the in-memory store is private to each process.
worker=
if [[ "${SECRETARY_STORE:-}" == neo4j ]]; then
  if [[ -z "${SECRETARY_MODEL:-}" && -z "${ANTHROPIC_API_KEY:-}" && ! -s "${SECRETARY_ANTHROPIC_API_KEY_FILE:-/nonexistent}" ]]; then
    export SECRETARY_MODEL=fake
    echo "worker: no ANTHROPIC_API_KEY, using the fake model" >&2
  fi
  (cd worker && exec uv run python -m secretary_worker.main) </dev/null &
  worker=$!
fi
set +m

stop() {
  trap - EXIT INT TERM
  kill -TERM -- "-$backend" "-$frontend" ${worker:+"-$worker"} 2>/dev/null || true
  wait 2>/dev/null || true
}
trap stop EXIT
trap 'exit 130' INT TERM

alive() { kill -0 "$backend" 2>/dev/null && kill -0 "$frontend" 2>/dev/null; }
healthy() { curl -sf --max-time 2 "$1" 2>/dev/null | grep -q '"status":"ok"'; }

# Not ready until the API answers its health check directly and through the
# Vite proxy. Otherwise stop both: no half-working state.
timeout=${DEV_READY_TIMEOUT:-60}
for ((i = 0; ; i++)); do
  alive || break
  if healthy http://127.0.0.1:$api/api/health && healthy http://localhost:$web/api/health; then
    echo "ready: http://localhost:$web (API healthy through the proxy)" >&2
    break
  fi
  if ((i >= timeout)); then
    echo "not ready after ${timeout}s:" >&2
    healthy http://127.0.0.1:$api/api/health || echo "  backend: no healthy answer on :$api/api/health" >&2
    healthy http://localhost:$web/api/health || echo "  frontend: :$web/api/health not reachable through the proxy" >&2
    echo "stopping both" >&2
    exit 1
  fi
  sleep 1
done

# While running: stop both when either process exits. If the uvicorn worker is
# gone but its reloader still runs (e.g. a syntax error during --reload), only
# warn, so the next save can recover. Checking the process, not HTTP, keeps the
# access log free of health checks.
worker_up() { pgrep -g "$backend" -f 'multiprocessing.spawn|multiprocessing-fork' >/dev/null; }
down=0
while alive; do
  sleep 2
  if worker_up; then
    ((down)) && echo "backend worker running again" >&2
    down=0
  elif ((!down)); then
    echo "WARNING: backend worker not running (reload error?), see its log above" >&2
    down=1
  fi
done

how() { # exit status of a finished child, in words
  local code=0
  wait "$1" 2>/dev/null || code=$?
  if ((code > 128)); then echo "killed by signal $((code - 128)) ($(kill -l $((code - 128)) 2>/dev/null))"; else echo "with code $code"; fi
}
kill -0 "$backend" 2>/dev/null || echo "$(date +%T) backend exited $(how "$backend"), stopping frontend" >&2
kill -0 "$frontend" 2>/dev/null || echo "$(date +%T) frontend exited $(how "$frontend"), stopping backend" >&2
exit 1
