# Local demo API

Start the dashboard from the repository root:

```bash
make demo
```

The command opens the claim dashboard in your browser after the local server
is ready. If your environment has no desktop browser, open
`http://127.0.0.1:8000/` manually. Use `make api` as an alias if preferred.
The interactive API reference is at `http://127.0.0.1:8000/docs`.

## Operations

- `GET /health` checks that the API is running.
- `GET /datasets` lists prepared datasets and their claim IDs.
- `GET /datasets/{dataset}/claims/{claim_id}` returns the selected claim
  manifest without attachment bytes.
- `POST /runs` processes exactly one claim. Send
  `{"dataset":"synthetic-dataset","claim_id":"CLM-SYN-001"}`.
  Choose `custom-test` to demonstrate the missing-attachment error.
- `GET /policies` returns the supported policy choices.
- `POST /claims` creates a claim from its policy, incident date, location,
  description, estimated amount, and optional attachments. The API generates
  the claim ID and submission timestamp. New claims and uploaded files are
  stored separately in the ignored `data/user-claims/` folder and can be
  processed from the **Submitted claims** dataset.
- `GET /results?dataset=synthetic-dataset&claim_id=CLM-SYN-001` reads the
  selected claim's EvidenceStore, decision, or error.

Runs are limited to the prepared datasets under `data/`. Each dataset has its
own output directory under `data/output/`, and the API allows one claim run at
a time.

The claim form accepts up to five TXT, MD, CSV, PNG, JPG, WEBP, or SVG files
(10 MB each, 20 MB total). PDF extraction is not currently supported. Claim
details and files are sent to the configured AI providers when a claim is
processed.
