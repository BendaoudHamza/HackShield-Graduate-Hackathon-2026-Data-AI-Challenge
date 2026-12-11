# Local demo API

Start the API from the repository root:

```bash
make api
```

Open `http://127.0.0.1:8000/` for the claim dashboard or
`http://127.0.0.1:8000/docs` for the interactive API reference.

## Operations

- `GET /health` checks that the API is running.
- `GET /datasets` lists prepared datasets and their claim IDs.
- `GET /datasets/{dataset}/claims/{claim_id}` returns the selected claim
  manifest without attachment bytes.
- `POST /runs` processes exactly one claim. Send
  `{"dataset":"synthetic-dataset","claim_id":"CLM-SYN-001"}`.
  Choose `custom-test` to demonstrate the missing-attachment error.
- `GET /results?dataset=synthetic-dataset&claim_id=CLM-SYN-001` reads the
  selected claim's EvidenceStore, decision, or error.

Runs are limited to the prepared datasets under `data/`. Each dataset has its
own output directory under `data/output/`, and the API allows one claim run at
a time.
