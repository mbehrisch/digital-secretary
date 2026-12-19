# Digital secretary

Self-hosted assistant for company and personal admin: letters and emails land in
an inbox, Claude reads them, files them into threads, puts deadlines on the
calendar and drafts replies. **Nothing is ever sent by the app**: drafts wait
for approval and are exported for Michael to send himself.

The product requirements and the build plan are in `docs/`.

| Folder | What |
|---|---|
| `frontend/` | React + TypeScript app, served by Caddy |
| `backend/` | FastAPI: API, auth, audit log, DAO layer (`app/dao/`) |
| `worker/` | Intake jobs and the swappable model interface |
| `modules/` | Topic modules (taxes first) |
| `deploy/` | Docker Compose, Caddy, backup and restore |

## Status

M0 done. M1 built (Compose stack on the WireGuard address, DAO with Neo4j,
audit log, backup and restore, passkeys with a TOTP fallback). M2 built: upload,
watched Nextcloud folder and Gmail labels feed an Inbox where Claude's cover
sheets wait for review. M3 built: threads, calendar with a private ICS feed,
Claude drafts with approval and export (never sent), Today screen. Next: the
M2 gate with real letters, sign-offs, then M4 (module loader, taxes module).
See the milestone table in `CLAUDE.md`.

## Development

`make help` lists all targets.

| Target | What |
|---|---|
| `make install` | Dev dependencies for backend, worker and frontend; skipped when `pyproject.toml` and `package-lock.json` have not changed |
| `make lint` / `make fmt` | Ruff and TypeScript checks / format and autofix Python |
| `make test` | All tests (set `NEO4J_TEST_URI` for the Neo4j DAO tests) |
| `make check` | Lint and test, like CI |
| `make dev` | Runs `make install`, checks ports and Neo4j, runs backend and frontend, waits until the API is healthy through the proxy (else stops both); Ctrl-C or either exiting stops both. Other ports: `DEV_API_PORT=8001 make dev` |
| `make dev-backend` | API with reload on :8000 |
| `make dev-frontend` | Vite dev server, proxies `/api` to :8000 |

By hand:

```sh
cd backend && uv venv && uv pip install -e '.[dev]' && uv run pytest
# with a Neo4j running: NEO4J_TEST_URI=bolt://localhost:7687 uv run pytest
cd frontend && npm ci && npm run dev    # proxies /api to localhost:8000
cd backend && SECRETARY_AUDIT_DIR=/tmp/audit uv run uvicorn app.main:app --reload
```

Your account (once, while `make dev` runs), then open the printed enrol link:

```sh
cd backend && set -a && source .env.dev && set +a && uv run python -m app.cli create-owner --email you@example.nl --name Michael
```

`set -a` and `source` are bash. In fish, wrap it in bash:

```fish
cd backend; bash -c 'set -a; source .env.dev; set +a; uv run python -m app.cli create-owner --email you@example.nl --name Michael'
```

The `make` targets work from any shell; the Makefile runs bash itself.

## Running the server

From the checkout on the server, after the setup in
[docs/server-setup.md](docs/server-setup.md):

| Target | What |
|---|---|
| `make secrets` | Create `deploy/secrets/` (once) |
| `make build` / `make up` | Build the images tagged with the git version / start the stack |
| `make down` / `make restart` | Stop (volumes are kept) / restart all services |
| `make ps` / `make logs S=backend` | Status / follow logs, optionally of one service |
| `make backup` | Run the backup now |
| `make restore DATE=YYYY-MM-DD` | Restore a backup |
| `make update` | Update to the latest `main` (below) |

`make update`:

1. Stops if the checkout has uncommitted changes to tracked files.
2. Pulls `main` (fast-forward only).
3. Builds the images, tagged with `git describe`.
4. Pulls the latest Neo4j image.
5. If the stack is running, backs it up first. This stops Neo4j for about a
   minute; `make update BACKUP=0` skips it.
6. Starts the new version, deletes unused images, shows the status and version.

## The DAO rule

Everything above `backend/app/dao/` talks to DAO interfaces and domain objects
only. All Cypher lives in `backend/app/dao/neo4j/queries.py`. A new database
means a new implementation that passes `tests/test_dao_contract.py`.

Server setup: [docs/server-setup.md](docs/server-setup.md). Local development and the agreed decisions: [CLAUDE.md](CLAUDE.md).
