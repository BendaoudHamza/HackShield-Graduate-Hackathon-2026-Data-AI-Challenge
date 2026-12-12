# VeriClaim: one command to install and run the whole program.
#
#   make            install what is missing, then start everything:
#                     customer portal  http://localhost:3000
#                     insurer workspace http://localhost:3000/admin
#                     API              http://localhost:8000/docs
#                   Ctrl-C stops the API and the portal (the database keeps running: make stop).
#   make help       every command
#
# Needs: Docker (with compose), uv, Node.js 20.9+ and npm, curl. Optional: Ollama (reads the documents and the
# damaged side; without it those readings fail safely and the claim goes to a person) and an NVIDIA card (faster).
# The first run downloads about 10 GB of models; the next ones start in seconds.

SHELL := /bin/bash
.DEFAULT_GOAL := run

API_PORT ?= 8000
WEB_PORT ?= 3000
# make SKIP_OLLAMA=1: do not download the Ollama models (no document or side reading)
SKIP_OLLAMA ?=

MODELS := models
DAMAGE_MODEL := $(MODELS)/damage_best.pt
PARTS_MODEL := $(MODELS)/parts_segmentation.pt
DAMAGE_URL := https://huggingface.co/shanexf/car-damage-yolo11m-ft/resolve/0f389e0277d4c92bdeb97f69f6c5a17a76325a02/damage_best.pt
DAMAGE_SHA := c3897968f77c7624a32a269ea6c8d92100f14d4383743f8be353de2f92e2d3e1
PARTS_URL := https://huggingface.co/mitbersh/car-parts-segmentation-m/resolve/0b9acbc20393a9c8d19a81405e9ba682b5eb3a69/parts_segmentation.pt
PARTS_SHA := df8fb1aef65a91c32796205d56104c92d00cf863ed650f65437608d477ff400b
OLLAMA_MODELS := numind/nuextract3:q4_k_m qwen3-vl:8b-instruct
SPEECH_MODEL := Qwen/Qwen3-ASR-0.6B-hf

BACKEND_SYNCED := backend/.venv/.make-synced
FRONTEND_DEPS := frontend/node_modules/.package-lock.json
FRONTEND_BUILD := frontend/.next/BUILD_ID
FRONTEND_SOURCES := $(shell find frontend/src frontend/public -type f 2>/dev/null) frontend/package.json \
	$(wildcard frontend/next.config.*) $(wildcard frontend/tsconfig.json)

.PHONY: run setup check deps db data models model-weights ollama-models speech-model test stop reset clean help

help:  ## this list
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-14s %s\n", $$1, $$2}'

# --------------------------------------------------------------------------- run

run: setup  ## install what is missing, then start the API and the portal (Ctrl-C stops them)
	@echo ""
	@echo "  Customer portal    http://localhost:$(WEB_PORT)"
	@echo "  Insurer workspace  http://localhost:$(WEB_PORT)/admin"
	@echo "  API                http://localhost:$(API_PORT)/docs"
	@echo "  Ctrl-C to stop."
	@echo ""
	@# Each server runs as itself (exec, no wrapper), so stopping its process id stops it. Programs started in the
	@# background ignore Ctrl-C: the trap sends them SIGTERM instead. When one of them stops, the other is stopped too.
	@(cd backend && exec .venv/bin/uvicorn vericlaim.api:app --host 127.0.0.1 --port $(API_PORT)) & api=$$!; \
	 (cd frontend && exec node_modules/.bin/next start -H 127.0.0.1 -p $(WEB_PORT)) & web=$$!; \
	 stop() { kill -TERM $$api $$web 2>/dev/null; wait $$api $$web 2>/dev/null; echo "VeriClaim stopped."; }; \
	 trap 'stop; exit 0' INT TERM; \
	 wait -n $$api $$web; stop

setup: check deps db data models $(FRONTEND_BUILD)  ## install everything and load the sample data, without starting

# --------------------------------------------------------------------------- tools

check:  ## check the tools are installed
	@ok=1; \
	 for tool in docker uv node npm curl; do \
	   command -v $$tool >/dev/null || { echo "missing: $$tool"; ok=0; }; \
	 done; \
	 docker compose version >/dev/null 2>&1 || { echo "missing: docker compose"; ok=0; }; \
	 if command -v node >/dev/null; then \
	   node -e 'const [a,b]=process.versions.node.split(".").map(Number); process.exit(a>20||(a===20&&b>=9)?0:1)' \
	     || { echo "Node.js 20.9 or newer is needed (found $$(node --version))"; ok=0; }; \
	 fi; \
	 if [ -z "$(SKIP_OLLAMA)" ] && ! command -v ollama >/dev/null; then \
	   echo "note: Ollama is not installed (https://ollama.com/download): documents and the damaged side will not be read"; \
	 fi; \
	 [ $$ok = 1 ] || { echo "Install the missing tools, then run make again."; exit 1; }

# --------------------------------------------------------------------------- dependencies

deps: $(BACKEND_SYNCED) $(FRONTEND_DEPS)  ## install the Python and Node packages

# --all-extras: transformers (speech model, reranker) and langfuse (tracing). --inexact: never removes a package.
$(BACKEND_SYNCED): backend/uv.lock backend/pyproject.toml
	cd backend && uv sync --all-extras --inexact
	@touch $@

$(FRONTEND_DEPS): frontend/package-lock.json frontend/package.json
	cd frontend && npm ci

$(FRONTEND_BUILD): $(FRONTEND_DEPS) $(FRONTEND_SOURCES)
	cd frontend && npm run build

# --------------------------------------------------------------------------- database and data

db:  ## start Postgres (Docker) and wait until it is ready
	@docker compose up -d postgres
	@for i in $$(seq 1 40); do \
	   docker compose exec -T postgres pg_isready -U vericlaim -d vericlaim >/dev/null 2>&1 && exit 0; sleep 1; \
	 done; echo "Postgres did not start: docker compose logs postgres"; exit 1

data: db $(BACKEND_SYNCED)  ## create the tables and load the sample policies and claims (keeps sent claims)
	cd backend && uv run --no-sync vericlaim-load

reset: db $(BACKEND_SYNCED)  ## reload the sample data from scratch: deletes every claim sent from the portal
	cd backend && uv run --no-sync vericlaim-load --reset

# --------------------------------------------------------------------------- models

models: model-weights ollama-models speech-model  ## download every model (about 10 GB the first time)

model-weights: $(DAMAGE_MODEL) $(PARTS_MODEL)

$(DAMAGE_MODEL):
	@mkdir -p $(MODELS)
	curl -fL --retry 3 -o $@.part $(DAMAGE_URL)
	@echo "$(DAMAGE_SHA)  $@.part" | sha256sum -c --quiet && mv $@.part $@

$(PARTS_MODEL):
	@mkdir -p $(MODELS)
	curl -fL --retry 3 -o $@.part $(PARTS_URL)
	@echo "$(PARTS_SHA)  $@.part" | sha256sum -c --quiet && mv $@.part $@

ollama-models:  ## the document reader and the side reader, in Ollama (skipped without Ollama)
	@if [ -n "$(SKIP_OLLAMA)" ] || ! command -v ollama >/dev/null; then exit 0; fi; \
	 ollama list >/dev/null 2>&1 || { echo "Ollama is installed but not running: start it (ollama serve), then run make again"; exit 1; }; \
	 for model in $(OLLAMA_MODELS); do \
	   ollama list | awk 'NR>1 {print $$1}' | grep -qx "$$model" || ollama pull "$$model"; \
	 done

speech-model: $(BACKEND_SYNCED)  ## the speech-to-text model (Hugging Face cache, 1.5 GB)
	@cd backend && uv run --no-sync python -c "from huggingface_hub import snapshot_download as get; \
	 exec('try: get(\'$(SPEECH_MODEL)\', local_files_only=True)\nexcept Exception: get(\'$(SPEECH_MODEL)\')')" \
	 >/dev/null

# --------------------------------------------------------------------------- tests and housekeeping

test: db $(BACKEND_SYNCED) $(FRONTEND_DEPS)  ## run the backend and frontend tests (no model needed)
	@docker compose exec -T postgres psql -U vericlaim -d vericlaim -tAc \
	   "select 1 from pg_database where datname = 'vericlaim_test'" | grep -q 1 \
	 || docker compose exec -T postgres createdb -U vericlaim vericlaim_test
	cd backend && uv run --no-sync pytest -q -m "not model"
	cd frontend && npm test

stop:  ## stop the database container (the data is kept)
	docker compose stop postgres

clean:  ## remove the installed packages and the portal build (keeps the models and the data)
	rm -rf backend/.venv frontend/node_modules frontend/.next
