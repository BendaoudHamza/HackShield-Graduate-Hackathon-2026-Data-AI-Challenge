# Same commands on both laptops. Run from the repository root.
.PHONY: setup test lint check cli up down

setup:
	cd src/backend && uv sync --frozen
	cd src/frontend && npm ci

test:
	cd src/backend && uv run pytest -q

lint:
	cd src/backend && uv run ruff check . && uv run ruff format --check .
	cd src/frontend && npm run typecheck

check: lint test

cli:
	cd src/backend && uv run python cli.py --all

up:
	docker compose up -d --build --wait

down:
	docker compose down
