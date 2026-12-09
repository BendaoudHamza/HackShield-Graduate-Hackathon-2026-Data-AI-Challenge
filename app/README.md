# VeriClaim demo app

From the repository root, with the project environment active:

```bash
pip install -r requirements.txt   # once; streamlit is included
streamlit run app/streamlit_app.py
```

Runs locally on CPU with no API key. The page follows the demo format in `SUBMISSION.md`:
incoming claim, specialist outputs, EvidenceStore, consistency and fraud score, decision with
citations, citation validator, blind arbiter proof, draft letter and trace. The "Evaluation" tab
renders `results/metrics.md` (regenerate it with `python -m vericlaim evaluate`).

The "Degrade this claim" toggles run the pipeline on a perturbed copy in a temporary folder;
nothing under `data/` or `results/` is written. The logic lives in `app/demo.py`; the smoke test is
`tests/test_streamlit_app.py`.

Vision hook: when the YOLO detector fills `attributes["detections"]` on an image evidence of a
raster attachment, `demo.draw_detections` draws the boxes. The demo claims use SVG illustrations,
so today the image card shows the SVG text fallback.
