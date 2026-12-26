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
# Default build attestations carry a timestamp: the image ID would change on every build and
# `make dev` would recreate the locally built containers (MinIO) each time.
export BUILDX_NO_DEFAULT_ATTESTATIONS := 1
COMPOSE := docker compose --project-directory $(COMPOSE_DIR) -f $(COMPOSE_DIR)/docker-compose.yml
PYTEST_MARK ?= not slow
VERSION ?= dev

.PHONY: help install env dev down migrate bootstrap seed canary audit-verify reset-dev \
        test test-backend test-frontend test-fast test-invariants eval-search migrations-check \
        lint lint-backend lint-frontend format openapi e2e build images ci

help: ## List the targets
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-18s %s\n", $$1, $$2}'

install: ## Install backend (uv) and frontend (pnpm) dependencies from the lock files
	(cd backend && uv sync --frozen)
	(cd frontend && pnpm install --frozen-lockfile)

# --- Development stack -------------------------------------------------------

env: ## Create or complete infra/compose/.env (fake values, never overwritten) and the local dev secrets
	bash $(COMPOSE_DIR)/scripts/sync-dev-env.sh
	bash $(COMPOSE_DIR)/scripts/gen-dev-secrets.sh

# One-shot initialisation services: `up --wait` treats their normal exit as a failure, so the
# long-running services are awaited first, then the one-shots run in the foreground and the
# target fails if any of them exits with a non-zero code.
DEV_INIT_SERVICES := minio-init openbao-init keycloak-dev-users

dev: env ## Start the development stack
	services="$$($(COMPOSE) config --services | grep -vxF $(addprefix -e ,$(DEV_INIT_SERVICES)))"
	$(COMPOSE) up -d --build --wait $$services
	$(COMPOSE) up --abort-on-container-failure $(DEV_INIT_SERVICES)

down: ## Stop the stack (volumes are kept)
	$(COMPOSE) down

migrate: env ## alembic upgrade head on the private and public databases
	$(COMPOSE) run --rm migrate

# Development values by default; override with `make bootstrap ORG=... EMAIL=... COUNTRY=...`.
ORG ?= plateforme
EMAIL ?= admin@dev.local
COUNTRY ?= CG
bootstrap: env ## kimoko bootstrap: main organisation, first org_admin and platform_operator (ORG, EMAIL, COUNTRY)
	$(COMPOSE) run --rm --no-deps api bootstrap --main-org-slug $(ORG) --admin-email $(EMAIL) --hosting-country $(COUNTRY)

seed: env ## kimoko seed-dev: fake data (refused outside dev)
	$(COMPOSE) run --rm --no-deps api seed-dev

canary: env ## kimoko bootstrap-canary: canary organisation, never published (dev and staging, SEC-19)
	$(COMPOSE) run --rm --no-deps api bootstrap-canary

# All chains by default; `make audit-verify AUDIT_ARGS="--org plateforme"` or `"--platform"`.
AUDIT_ARGS ?= --all
audit-verify: env ## kimoko audit verify: recompute journal chains (AUDIT_ARGS, default --all; exit 1 if broken)
	$(COMPOSE) run --rm --no-deps api audit verify $(AUDIT_ARGS)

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

eval-search: ## Search evaluation set (50 queries, score in the first 5 results, ADR 0056)
	cd backend && uv run pytest tests/integration/search/test_search_eval.py -q -s -m "$(PYTEST_MARK)"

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
	(cd backend && uv run ruff format . && uv run ruff check --fix .)
	(cd frontend && pnpm exec prettier --write .)

openapi: ## Regenerate contracts/*.json and the TS clients (packages/api-*)
	(cd backend && uv run kimoko openapi --output ../contracts)
	(cd frontend && pnpm --filter "@kimoko/api-*" generate)

e2e: ## Playwright on the full stack
	if [ -f frontend/e2e/package.json ]; then cd frontend && pnpm --filter @kimoko/e2e e2e; \
	else echo "Aucun parcours e2e avant E4 (ROADMAP.md) : rien à exécuter."; fi

# --- Build -------------------------------------------------------------------

build: ## Build the frontend applications
	cd frontend && pnpm -r build

images: ## Build the four images locally (DEPLOYMENT.md §4)
	docker build -f backend/Dockerfile -t kimoko-backend:$(VERSION) backend
	docker build -f backend/Dockerfile.ingest -t kimoko-backend-ingest:$(VERSION) backend
	docker build -f frontend/apps/web/Dockerfile -t kimoko-web:$(VERSION) frontend
	docker build -f frontend/apps/portal/Dockerfile -t kimoko-portal:$(VERSION) frontend

ci: install lint test migrations-check build images ## What the CI runs
