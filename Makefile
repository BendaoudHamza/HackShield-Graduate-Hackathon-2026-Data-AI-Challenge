DATASET_PATH ?= data/synthetic-dataset
OUTPUT_DIR ?= data/output
CLAIM_ID ?=

run:
	@test -n "$(CLAIM_ID)" || (echo "Set CLAIM_ID, e.g. CLAIM_ID=CLM-SYN-001"; exit 1)
	uv run python -m src.orchestrator \
	  --dataset-path "$(DATASET_PATH)" \
	  --output-dir "$(OUTPUT_DIR)" \
	  --claim-id "$(CLAIM_ID)"

demo:
	uv run python -m api.launch

api: demo

.PHONY: api demo run test

test:
	uv run python -m unittest discover -s tests -v
