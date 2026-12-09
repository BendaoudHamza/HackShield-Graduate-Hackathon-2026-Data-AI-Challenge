# VeriClaim demo app

From the repository root, using the project virtual environment's Python
(a plain `streamlit run` may use another Python and fail with "No module named rank_bm25"):

```powershell
# Windows
.\.venv\Scripts\python.exe -m streamlit run app/streamlit_app.py
```

```bash
# macOS / Linux
.venv/bin/python -m streamlit run app/streamlit_app.py
```

Setup and other commands: [docs/run.md](../docs/run.md). Runs locally on CPU with no API key. The page follows the demo format in `SUBMISSION.md`:
incoming claim, specialist outputs, EvidenceStore, consistency and fraud score, decision with
citations, citation validator, blind arbiter proof, draft letter and trace. The "Evaluation" tab
renders `results/metrics.md` (regenerate it with `python -m vericlaim evaluate`).

The "Degrade this claim" toggles run the pipeline on a perturbed copy in a temporary folder;
nothing under `data/` or `results/` is written. The logic lives in `app/demo.py`; the smoke test is
`tests/test_streamlit_app.py`.

Photos: for a raster attachment, the image card shows the photo with the YOLO boxes
(`demo.draw_detections`) and a list of detections. The "Photos" claims (PHO-001 to PHO-003) use
VehiDE test photos, which are not committed; see `data/demo-photo-claims/README.md`. Without them,
or without the model, the card says "vision model unavailable" and the claim goes to human review.
The synthetic claims use SVG illustrations, which are read from their text and metadata.
