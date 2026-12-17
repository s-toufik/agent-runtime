.DEFAULT_GOAL := help

help: ## List the targets
	@grep -E '^[a-z_-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

install: ## Install the dependencies, the dev tools included
	uv sync --group dev

lock: ## Refresh the lockfile, or only PACKAGE=<name>
	uv lock $(if $(PACKAGE),--upgrade-package $(PACKAGE),--upgrade)

format: ## Format the code
	uv run ruff format .

lint: ## Lint the code
	uv run ruff check .

imports: ## Check the import contracts
	uv run lint-imports .importlinter

typecheck: ## Type-check the code
	uv run ty check

test: ## Run the tests
	uv run pytest -n auto --disable-warnings

check: ## Run every check CI runs
	uv run ruff format --check .
	$(MAKE) lint imports typecheck test

migrate: ## Apply the migrations to DATABASE_URL
	uv run pycraftcore-migrate migrations

run: ## Serve the agent named by AGENT on localhost:8001
	uv run granian --interface asgi --factory --host 127.0.0.1 --port 8001 --access-log bootstrap.application.agent_application:create_agent_application

image: ## Build the image as agent-runtime:local
	docker build -f devops/docker/Dockerfile -t agent-runtime:local .

hooks: ## Install the git hooks
	uv run pre-commit install --hook-type pre-commit --hook-type pre-push
