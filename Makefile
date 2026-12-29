# Shortcuts for running the app in Docker. Type `make` to list them.
.DEFAULT_GOAL := help
.PHONY: help up stop restart logs ps db migrate psql admin password email costs purge test lint disk clean

help: ## List these commands
	@grep -E '^[a-z]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  make %-9s %s\n", $$1, $$2}'

# --- run the app

up: ## Start the whole app at http://localhost:8003/app/ ; saved code changes show up by themselves
	docker compose up -d
	@echo "Open http://localhost:8003/app/ (give it a few seconds to start)"

stop: ## Stop everything; your data is kept
	docker compose stop

restart: ## Restart the API and web app
	docker compose up -d --force-recreate --no-deps app web

logs: ## Follow the API and web app's output (Ctrl+C to leave)
	docker compose logs -f --tail 100 app web

ps: ## Show what is running
	docker compose ps

# --- database and admin (the app must be running for admin, costs and purge)

db: ## Start only Postgres, to run the API and web app directly
	docker compose up -d --wait postgres

migrate: ## Run new migrations (`make up` already does this)
	docker compose run --rm app alembic upgrade head

psql: db ## Open a database prompt (\q to leave)
	docker compose exec postgres psql -U tutor -d tutor_core

admin: ## Create an admin: make admin email=you@example.com
	@test -n "$(email)" || { echo "Usage: make admin email=you@example.com"; exit 1; }
	docker compose exec app python -m app.accounts.create_admin "$(email)"

password: ## Set a new password for someone locked out: make password login=rafi_7
	@test -n "$(login)" || { echo "Usage: make password login=<email or username>"; exit 1; }
	docker compose exec app python -m app.accounts.reset_password "$(login)"

email: ## Send a test email: make email to=you@example.com
	@test -n "$(to)" || { echo "Usage: make email to=you@example.com"; exit 1; }
	docker compose exec app python -m app.core.mail "$(to)"

costs: ## AI cost report for the last 30 days
	docker compose exec app python -m app.usage.report

purge: ## Delete accounts whose waiting period after "delete my account" is over
	docker compose exec app python -m app.privacy.purge

# --- checks (run directly, not in Docker)

test: db ## Run the backend and web tests
	uv run pytest
	cd web && npm test

lint: ## Check formatting and lint
	uv run ruff format --check .
	uv run ruff check .

# --- disk space

disk: ## Show how much disk Docker uses
	docker system df

clean: ## Free disk: old images and build cache of ALL projects, never databases (next build is slower)
	docker image prune -f
	docker builder prune -f
