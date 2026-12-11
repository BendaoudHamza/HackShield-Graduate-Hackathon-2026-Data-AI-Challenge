VERICLAIM_PORT ?= 8081

.PHONY: up down test evaluate
up:
	VERICLAIM_PORT=$(VERICLAIM_PORT) docker compose up --build -d
down:
	docker compose down
test:
	python -m unittest discover -s backend/tests -v
evaluate:
	python -m backend.evaluate
