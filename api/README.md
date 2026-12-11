# Local demo API

Start the API from the repository root:

```bash
make api
```

Open `http://127.0.0.1:8000/docs` for the interactive API interface.

## Operations

- `GET /health` checks that the API is running.
- `GET /datasets` lists the prepared datasets and claim IDs.
- `POST /runs` runs a dataset. Send `{"dataset":"custom-test"}` to
  demonstrate the missing attachment case, or `{"dataset":"synthetic-dataset"}`
  to run the four standard claims. The response includes terminal output and
  the dataset's latest evidence, decisions, and errors. Its `status` is
  `completed`, `completed_with_errors`, or `failed`.
- `GET /results?dataset=custom-test` reads the latest output files for a
  dataset.

Runs are limited to the prepared datasets under `data/`. The API allows one
pipeline run at a time because the orchestrator writes shared output files to
`data/output/`.
