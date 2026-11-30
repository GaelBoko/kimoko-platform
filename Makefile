# Kimoko — single entry point for every command (CLAUDE.md §8, DEPLOYMENT.md §21.2).
# Recipes run in bash. On Windows, Git Bash is used explicitly (never the WSL `bash.exe`).

ifeq ($(OS),Windows_NT)
SHELL := $(or $(wildcard C:/PROGRA~1/Git/usr/bin/bash.exe),$(wildcard C:/PROGRA~1/Git/bin/bash.exe),bash.exe)
else
SHELL := bash
endif
.SHELLFLAGS := -eu -o pipefail -c
.ONESHELL:
.DEFAULT_GOAL := help

COMPOSE_DIR := infra/compose
COMPOSE := docker compose --project-directory $(COMPOSE_DIR) -f $(COMPOSE_DIR)/docker-compose.yml
PYTEST_MARK ?= not slow
VERSION ?= dev

.PHONY: help install env dev down migrate seed reset-dev \
        test test-backend test-frontend test-fast test-invariants migrations-check \
        lint lint-backend lint-frontend format openapi e2e build images ci

help: ## List the targets
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-18s %s\n", $$1, $$2}'

install: ## Install backend (uv) and frontend (pnpm) dependencies from the lock files
	cd backend && uv sync --frozen
	cd frontend && pnpm install --frozen-lockfile

# --- Development stack -------------------------------------------------------

env: ## Create infra/compose/.env (fake values) and the local dev secrets if missing
	[ -f $(COMPOSE_DIR)/.env ] || cp $(COMPOSE_DIR)/.env.example $(COMPOSE_DIR)/.env
	bash $(COMPOSE_DIR)/scripts/gen-dev-secrets.sh

dev: env ## Start the development stack
	$(COMPOSE) up -d --build --wait

down: ## Stop the stack (volumes are kept)
	$(COMPOSE) down

migrate: env ## alembic upgrade head on the private and public databases
	$(COMPOSE) run --rm migrate

seed: env ## kimoko seed-dev: fake data (refused outside dev)
	$(COMPOSE) run --rm --no-deps api seed-dev

reset-dev: ## Destroy dev volumes and secrets (refused unless KIMOKO_ENVIRONMENT=dev, DEP-19)
	bash $(COMPOSE_DIR)/scripts/reset-dev.sh

# --- Tests -------------------------------------------------------------------

test: test-backend test-frontend ## Backend (pytest) + frontend (vitest)

test-backend:
	cd backend && uv run pytest -m "$(PYTEST_MARK)"

test-frontend:
	cd frontend && pnpm -r test

test-fast: ## Unit tests only (< 30 s)
	cd backend && uv run pytest tests/unit -q -m "$(PYTEST_MARK)"

test-invariants: ## Invariant and security tests (canaries, isolation)
	cd backend && uv run pytest tests/invariants tests/security -q -m "$(PYTEST_MARK)"

migrations-check: ## upgrade head -> downgrade base -> upgrade head on both databases
	cd backend && uv run pytest tests/integration/migrations -q

# --- Quality -----------------------------------------------------------------

lint: lint-backend lint-frontend ## ruff, mypy, import-linter, boundaries, forbidden names, eslint, prettier, tsc

lint-backend:
	cd backend
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy
	uv run lint-imports
	uv run python scripts/check_module_boundaries.py
	uv run python scripts/check_forbidden_names.py

lint-frontend:
	cd frontend
	pnpm -r lint
	pnpm exec prettier --check .
	pnpm -r typecheck

format: ## ruff format + prettier --write
	cd backend && uv run ruff format . && uv run ruff check --fix .
	cd frontend && pnpm exec prettier --write .

openapi: ## Regenerate contracts/*.json and the TS clients (packages/api-*)
	cd backend && uv run kimoko openapi --output ../contracts
	cd frontend && pnpm --filter "@kimoko/api-*" generate

e2e: ## Playwright on the full stack
	if [ -f frontend/e2e/package.json ]; then cd frontend && pnpm --filter @kimoko/e2e test; \
	else echo "Aucun parcours e2e avant E4 (ROADMAP.md) : rien à exécuter."; fi

# --- Build -------------------------------------------------------------------

build: ## Build the frontend applications
	cd frontend && pnpm -r build

images: ## Build the four images locally (DEPLOYMENT.md §4)
	docker build -f backend/Dockerfile -t kimoko-backend:$(VERSION) backend
	docker build -f backend/Dockerfile.ingest --build-arg BASE_IMAGE=kimoko-backend:$(VERSION) \
		-t kimoko-backend-ingest:$(VERSION) backend
	docker build -f frontend/apps/web/Dockerfile -t kimoko-web:$(VERSION) frontend
	docker build -f frontend/apps/portal/Dockerfile -t kimoko-portal:$(VERSION) frontend

ci: install lint test migrations-check build images ## What the CI runs
