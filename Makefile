DATASET_PATH ?= data/synthetic-dataset
OUTPUT_DIR ?= data/output

run:
	uv run python -m src.orchestrator \
	  --dataset-path "$(DATASET_PATH)" \
	  --output-dir "$(OUTPUT_DIR)"

api:
	uv run uvicorn api.main:app --reload

.PHONY: api run test

test:
	uv run python -m unittest discover -s tests -v
