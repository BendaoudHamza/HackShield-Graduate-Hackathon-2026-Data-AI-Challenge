# VeriClaim — developer commands
# Run `make` or `make help` for the list.

SHELL := /bin/bash
PYTHON ?= python3
VENV ?= .venv
PIP := $(VENV)/bin/pip
PY := $(VENV)/bin/python
PORT ?= 8501
API_PORT ?= 8000
IMAGE ?= vericlaim
DOCKER ?= docker
COMPOSE ?= docker compose
EXTRAS ?= dev,ocr,audio,demo
DOCKER_EXTRAS ?= ocr,audio,demo
STAMP := $(VENV)/.installed

.PHONY: help venv install install-core install-vision run demo api sample eval test e2e benchmark report slides docker-build docker-build-vision docker-run docker-api compose-up compose-down clean distclean

help: ## Show this help
	@echo "VeriClaim targets:"
	@grep -E '^[a-zA-Z0-9_.-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2}'

venv: ## Create the local virtual environment
	@test -d $(VENV) || $(PYTHON) -m venv $(VENV)

$(STAMP): pyproject.toml | venv
	$(PIP) install --upgrade pip
	$(PIP) install -e ".[$(EXTRAS)]"
	@touch $(STAMP)

install: $(STAMP) ## Install core + tests + OCR + audio + portal (no vision weights)

install-core: venv ## Install only the core package (CLI, API, tests not included)
	$(PIP) install -e .

install-vision: install ## Add the optional photo detector and download its weights
	$(PIP) install -e ".[vision]"
	$(PY) scripts/download_vision_model.py

run: install ## Start the Streamlit portal on PORT (default 8501)
	STREAMLIT_BROWSER_GATHER_USAGE_STATS=false $(VENV)/bin/streamlit run demo/app.py --server.address 0.0.0.0 --server.port $(PORT) --server.headless true --browser.gatherUsageStats false

demo: run ## Alias for run

api: install ## Start the FastAPI service on API_PORT (default 8000)
	$(VENV)/bin/vericlaim serve --port $(API_PORT)

sample: install ## Run the bundled demo dossier and write results/example-decision.json
	$(VENV)/bin/vericlaim run data/sample-claim --out results/example-decision.json

eval: install ## Run the official cases + perturbations and refresh results/METRICS.md
	$(VENV)/bin/vericlaim eval

test: install ## Run the full pytest suite
	$(VENV)/bin/pytest -q

e2e: install ## Run the eight end-to-end checks across every shipped input type
	$(PY) scripts/run_e2e_checks.py

benchmark: install ## Run the 40-claim held-out benchmark
	$(PY) scripts/run_benchmark.py

report: install ## Rebuild the EN + FR PDFs (requires Chrome/Chromium)
	$(PY) scripts/build_report.py

slides: install ## Rebuild the 12-slide PDF deck (requires Chrome/Chromium)
	$(PY) scripts/build_slides.py

docker-build: ## Build the Docker image (default extras: OCR, audio, portal)
	$(DOCKER) build --build-arg EXTRAS="$(DOCKER_EXTRAS)" -t $(IMAGE) .

docker-build-vision: ## Build the Docker image with the optional vision stack
	$(DOCKER) build --build-arg EXTRAS="$(DOCKER_EXTRAS),vision" -t $(IMAGE)-vision .

docker-run: docker-build ## Run the portal in Docker on PORT (default 8501)
	$(DOCKER) run --rm -p $(PORT):8501 $(IMAGE)

docker-api: docker-build ## Run the API in Docker on API_PORT (default 8000)
	$(DOCKER) run --rm -p $(API_PORT):8000 $(IMAGE) vericlaim serve --host 0.0.0.0 --port 8000

compose-up: ## Start portal + API with Docker Compose
	$(COMPOSE) up --build

compose-down: ## Stop Docker Compose services
	$(COMPOSE) down

clean: ## Remove caches, local runs and temporary report HTML
	rm -rf .pytest_cache var report/*.html
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	find . -name "*.pyc" -delete
	@echo "cleaned caches and local run state"

distclean: clean ## Remove caches and the virtual environment
	rm -rf $(VENV)
	@echo "removed $(VENV)"
