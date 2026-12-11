# Running VeriClaim

This is the one-page runner guide. Everything below is local; no external service or
API key is required.

## Requirements

- Python 3.11+
- `make`
- macOS/Linux (Windows: use WSL, or the manual commands at the bottom)

## 3-command quickstart

```bash
make install     # venv + core + tests + OCR + audio + Streamlit portal
make run         # http://localhost:8501
make test        # 229 tests
```

`make run` opens the portal on port 8501. In the browser, choose **Démonstration**,
pick a dossier and click **Analyser le dossier**; or switch to **Déposer un dossier**
to upload the sample ZIP, and **Évaluation** / **File de revue** for the other modes.

## Make targets

| Command | What it does |
|---|---|
| `make help` | List all targets |
| `make install` | Install the full local demo (dev, OCR, audio, portal) |
| `make install-core` | Install only the core package (CLI/API) |
| `make install-vision` | Add the optional photo detector and download its weights |
| `make run` | Start the portal on `PORT` (default 8501) |
| `make api` | Start the API on `API_PORT` (default 8000) |
| `make sample` | Run `data/sample-claim` and write a decision JSON |
| `make eval` | Run the official cases + perturbations, refresh metrics |
| `make e2e` | Run the 8 end-to-end checks across every input type |
| `make benchmark` | Run the 40-claim held-out benchmark |
| `make report` / `make slides` | Rebuild the PDFs (Chrome/Chromium required) |
| `make clean` / `make distclean` | Remove runtime state / also remove `.venv` |

Ports:

```bash
make run PORT=8502
make api API_PORT=8001
```

## What is optional

- `make install` already includes OCR (scanned estimates) and audio (local Whisper).
- Real-photo detection needs the optional vision extra:
  ```bash
  make install-vision
  export IMAGE_MODEL_PATH=models/vehide_damage_v2.pt
  ```
- The demo, PDF, Markdown, OCR and audio paths work without any provider key.

## Manual install (no Make)

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev,ocr,audio,demo]"
streamlit run demo/app.py          # portal
vericlaim run data/sample-claim --out results/example-decision.json
pytest -q
```

## Troubleshooting

- **`streamlit: command not found`** — run `make install` (the `[demo]` extra installs it).
- **Port already in use** — `make run PORT=8502` or stop the other process.
- **First voice run is slow** — Whisper downloads its local model once.
- **No `make` on Windows** — use the manual commands above, or WSL.
- **PDF rebuild fails** — only report/deck rebuilding needs Chrome/Chromium; the app does
  not. The committed PDFs are already in `report/`.
