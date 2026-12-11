# VeriClaim CW9

VeriClaim checks synthetic automobile insurance claims against a policy
and repair estimate. Its single-page reviewer demo shows coverage,
eligible payment, review routing and traceable source evidence.

## Docker demo

With Docker Compose installed, run:

```bash
make up VERICLAIM_PORT=8081
```

Open [VeriClaim](http://localhost:8081/). Select **CLM-SYN-001**, click
**Load sample claim**, then **Check coverage**. The expected result is
**Covered** with **€1,550** after deductible. Click **Use windshield
estimate** and check again. This changes the result to **Needs review**
for the same claim ID. **Review details** shows the exact conflicting
quote line and applicable clauses. See [the self-guided demo](demo/README.md).

The Compose demo runs Python 3.13, FastAPI, React/Vite and Nginx.
It requires no API key or local model. Use `make down` to stop it.

## Local development

From the repository root, use Python 3.13 and Node 20.19 or newer.

```bash
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements-eval.txt
uvicorn backend.app.main:app --port 8082
```

In another terminal run `cd frontend && npm ci && npm run dev`. Open
[the Vite development page](http://localhost:5173/review.html).

The v1 FastAPI route acts as the controller, Pydantic models as request DTOs,
and the synthetic policy lookup as the repository. Extractors record
filename, page, line and source text. The final rules receive structured
evidence and check that citations resolve to the EvidenceStore. See
[the API contract](contracts/claims-api.md) and
[optional Ollama setup](backend/LLM.md).

## Testing and results

```bash
make test
make evaluate
```

See [evaluation artifacts](results/README.md) and the
[public report](output/pdf/VeriClaim-Report.pdf). The development fixtures
measure expected synthetic behavior. They lack verified real-world fraud
labels. TXT and selectable-text PDF are supported. OCR and vehicle-photo
analysis are outside the v1 review flow.

Only synthetic data belongs in the public submission. Keep credentials and
the registration copy of the report private.
