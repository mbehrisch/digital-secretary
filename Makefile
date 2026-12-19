# Digital secretary. `make help` lists the targets.
# Dev targets run on a laptop; server targets run on the server from the checkout.

SHELL := bash
.SHELLFLAGS := -euo pipefail -c
.DEFAULT_GOAL := help

COMPOSE := docker compose --project-directory deploy -f deploy/docker-compose.yml
VERSION ?= $(shell git describe --tags --always --dirty 2>/dev/null || echo dev)
BACKUP ?= 1   # make update BACKUP=0 skips the backup before the update

.PHONY: help
help: ## List the targets
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

## ---- development ----

.PHONY: install
install: backend/.venv/.installed worker/.venv/.installed frontend/node_modules/.installed ## Install dev dependencies (skipped when nothing changed)

worker/.venv/.installed: backend/pyproject.toml  # the worker installs the backend too

%/.venv/.installed: %/pyproject.toml
	cd $* && uv venv -q --allow-existing && uv pip install -q -e '.[dev]'
	touch $@

frontend/node_modules/.installed: frontend/package-lock.json
	cd frontend && npm ci
	touch $@

.PHONY: lint
lint: ## Ruff and TypeScript checks
	cd backend && uv run ruff check . && uv run ruff format --check .
	cd worker && uv run ruff check . && uv run ruff format --check .
	cd frontend && npm run lint

.PHONY: fmt
fmt: ## Format and autofix Python code
	cd backend && uv run ruff check --fix . && uv run ruff format .
	cd worker && uv run ruff check --fix . && uv run ruff format .

.PHONY: test
test: ## Run all tests (set NEO4J_TEST_URI for the Neo4j DAO tests)
	cd backend && uv run pytest -q
	cd worker && uv run pytest -q
	cd frontend && npm test

.PHONY: check
check: lint test ## Lint and test, like CI

.PHONY: dev
dev: install ## Install if needed, run backend and frontend together (checks ports; Ctrl-C or either failing stops both)
	scripts/dev.sh

.PHONY: dev-backend
dev-backend: | backend/.env.dev ## Run the API with reload on :8000 (settings from backend/.env.dev)
	cd backend && set -a && source .env.dev && set +a && uv run uvicorn app.main:app --reload

backend/.env.dev:
	cp backend/.env.dev.example $@

.PHONY: dev-worker
dev-worker: | backend/.env.dev ## Run the worker (reader, watched folder) against the dev Neo4j
	cd worker && set -a && source ../backend/.env.dev && set +a && uv run python -m secretary_worker.main

.PHONY: dev-frontend
dev-frontend: ## Run the Vite dev server (proxies /api to :8000)
	cd frontend && npm run dev

## ---- server ----

deploy/.env:
	@echo "deploy/.env missing: cp deploy/.env.example deploy/.env and fill it in"; exit 1

.PHONY: secrets
secrets: ## Create deploy/secrets/ (once)
	deploy/init-secrets.sh

.PHONY: build
build: deploy/.env ## Build the images, tagged with the git version
	SECRETARY_VERSION=$(VERSION) $(COMPOSE) build

.PHONY: up
up: deploy/.env ## Start the stack
	SECRETARY_VERSION=$(VERSION) $(COMPOSE) up -d

.PHONY: down
down: ## Stop the stack (volumes are kept)
	$(COMPOSE) down

.PHONY: restart
restart: ## Restart all services
	$(COMPOSE) restart

.PHONY: ps
ps: ## Service status
	$(COMPOSE) ps

.PHONY: logs
logs: ## Follow logs (make logs S=backend for one service)
	$(COMPOSE) logs -f --tail=100 $(S)

.PHONY: backup
backup: deploy/.env ## Run the backup now
	deploy/backup/backup.sh

.PHONY: restore
restore: deploy/.env ## Restore a backup: make restore DATE=2026-12-06
	@test -n "$(DATE)" || { echo "usage: make restore DATE=YYYY-MM-DD"; exit 1; }
	deploy/backup/restore.sh $(DATE)

.PHONY: update
update: deploy/.env ## Pull main, build, back up, restart on the new version
	@test -z "$$(git status --porcelain --untracked-files=no)" || { echo "local changes in the checkout, stopping"; exit 1; }
	git pull --ff-only
	$(MAKE) --no-print-directory build
	$(COMPOSE) pull neo4j
	@if [ "$(strip $(BACKUP))" = 1 ] && [ -n "$$($(COMPOSE) ps -q neo4j)" ]; then $(MAKE) --no-print-directory backup; fi
	$(MAKE) --no-print-directory up
	docker image prune -f
	$(COMPOSE) ps
	@echo "now on $$(git describe --tags --always --dirty)"
