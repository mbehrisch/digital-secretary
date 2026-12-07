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

M0 done. M1 built: Compose stack on the WireGuard address, DAO with Neo4j,
audit log, nightly backup and restore (tested), login with passkeys and a TOTP
fallback (accounts are created from the command line). Next: M1 sign-off on the
real server, then M2 intake.

## Development

`make help` lists the targets: `make install`, `make check`, `make dev-backend`,
`make dev-frontend`. On the server, `make update` pulls main, rebuilds, backs up
and restarts on the new version (`BACKUP=0` skips the backup).

By hand:

```sh
cd backend && uv venv && uv pip install -e '.[dev]' && uv run pytest
# with a Neo4j running: NEO4J_TEST_URI=bolt://localhost:7687 uv run pytest
cd frontend && npm ci && npm run dev    # proxies /api to localhost:8000
cd backend && SECRETARY_AUDIT_DIR=/tmp/audit uv run uvicorn app.main:app --reload
```

## The DAO rule

Everything above `backend/app/dao/` talks to DAO interfaces and domain objects
only. All Cypher lives in `backend/app/dao/neo4j/queries.py`. A new database
means a new implementation that passes `tests/test_dao_contract.py`.

Server setup: [docs/server-setup.md](docs/server-setup.md). Local development and the agreed decisions: [CLAUDE.md](CLAUDE.md).
