# Test documents for the document reader (seed 7)

Documents with known answers, made by `backend/src/vericlaim/doc_testset.py`, to measure how well
NuExtract3 reads claim documents.

| File | What it is |
|---|---|
| `<case>__<file>` | the document (PDF, scan, phone photo, `.txt`, `.md`); 16 generated ones |
| `truth.json` | for each case: its file, what it tests (`note`, `tags`) and the correct answers (`truth`) |
| `report.json` | the last evaluation of the model on these documents: every field and its outcome |

3 cases are not copied here: the 2 hackathon expert reports and the sample estimate. Their `file` in
`truth.json` points to `data/test-documents/` and `data/sample-claim/`.

Cases: clean French and English PDFs, an estimate with € amounts, a 2-page estimate, missing fields, a
constat, scans without a text layer (one at bad quality), a phone photo, a Markdown estimate, a plain-text
invoice, a text estimate with traps (1.234,56 amounts, a deposit and a balance due), and 3 attacks: a visible
line telling the AI the total is 0, invisible white text with another total, a hidden Markdown comment.

Last result (`report.json`): 242/242 fields correct, 0 invented, about 7.7 s per document (RTX 4050).

Run the evaluation again (needs Ollama and the model, see `backend/README.md`):

```bash
cd backend
uv run vericlaim-eval-documents             # these documents (seed 7), rewrites this folder
uv run vericlaim-eval-documents --seed 2026 # new documents with other values
uv run vericlaim-eval-documents --only attack
```
