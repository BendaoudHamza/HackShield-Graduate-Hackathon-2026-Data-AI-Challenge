run:
	uv run python -m src.orchestrator

.PHONY: test

test:
	uv run python -m unittest discover -s tests -v
