# Third-party licences

What VeriClaim uses, with the licence **as found on 2026-12-10** in the installed package metadata
(`importlib.metadata` for Python, `node_modules/<package>/package.json` for npm), the model cards
in the local Hugging Face cache, and `ollama show qwen2.5:3b --license`. Versions are the ones
pinned in `requirements.txt`, `requirements-voice.txt` and `web/package.json`. This is a summary
for the jury and a future team, not legal advice; each project's own licence text is authoritative.

**This repository has no LICENSE file on purpose.** The base repository belongs to the hackathon
organisers, so the team cannot choose a licence for it; our code is shared under whatever terms
the organisers set.

## What matters for production

| Item | Licence found | Consequence |
|---|---|---|
| Ultralytics 8.4.231 and our fine-tuned weights `models/damage_yolo11s.pt` | AGPL-3.0 (package metadata: "GNU Affero General Public License v3 or later"). Ultralytics' licensing page treats models trained with its code as covered too (not re-checked offline here) | Fine for this open hackathon prototype. A closed commercial service would need an **Ultralytics Enterprise licence**, or a detector under a permissive licence (for example an Apache-2.0 / MIT detector retrained on VehiDE) |
| Qwen2.5 3B (`qwen2.5:3b` through Ollama, optional, off by default) | **Qwen RESEARCH LICENSE AGREEMENT** (release date 19 Sep 2024): use "for non-commercial purposes only"; commercial use needs a licence from Alibaba Cloud | Research / evaluation only. Production would switch to a Qwen2.5 size released under Apache-2.0 (the 3B is not one of them; only `qwen2.5:3b` is installed here, so the other cards were not checked locally) or another permissive model. The decision never depends on the LLM, so swapping it changes only the optional rewording |
| VehiDE dataset (Kaggle, hendrichscullen) | Apache 2.0, as stated on the Kaggle page (recorded in [data/vehide/README.md](data/vehide/README.md)) | Attribution required (done in README, models/README.md and here). **Images are never committed.** A few test photos appear in the screenshots, with the licence-plate stamp blurred |
| Partner logos (AXA, Centrale Casablanca, SecDojo) in `web/src/assets/partners/` | Trademarks of their owners; no licence is granted | Shown only as **event credit** for the HackShield Graduate Hackathon 2026, unmodified, on the AXA-blue header. Not part of the app's brand; remove them outside the event |

## Python (runtime)

| Package | Version | Licence (metadata) | Link | How we use it |
|---|---|---|---|---|
| fastapi | 0.166.0 | MIT | https://github.com/fastapi/fastapi | Web API (`api/`) |
| starlette | 1.10.0 | BSD-3-Clause | https://github.com/Kludex/starlette | Under FastAPI (static files, test client) |
| uvicorn | 0.56.0 | BSD-3-Clause | https://uvicorn.dev/ | Local web server (`python -m vericlaim serve`) |
| python-multipart | 0.0.34 | Apache-2.0 | https://github.com/Kludex/python-multipart | Form and file uploads |
| pydantic | 2.14.4 | MIT | https://github.com/pydantic/pydantic | Evidence, decision and API models |
| jsonschema | 4.26.0 | MIT | https://github.com/python-jsonschema/jsonschema | EvidenceStore schema validation |
| typer | 0.29.3 | MIT | https://github.com/fastapi/typer | Command line (`python -m vericlaim`) |
| pypdf | 7.3.1 | BSD-3-Clause | https://github.com/py-pdf/pypdf | Reading repair-quote PDFs |
| rank_bm25 | 0.2.2 | Apache 2.0 ("Apache2.0" in metadata) | https://github.com/dorianbrown/rank_bm25 | Contract clause retrieval |
| ultralytics | 8.4.231 | **AGPL-3.0** | https://ultralytics.com | YOLO11s damage detector (training and inference) |
| torch | 2.11.0 | BSD-3-Clause | https://pytorch.org | Under Ultralytics |
| torchvision | 0.26.0 | BSD | https://github.com/pytorch/vision | Under Ultralytics |
| opencv-python | 5.1.0.95 | Apache 2.0 | https://github.com/opencv/opencv-python | Under Ultralytics (image loading) |
| pillow | 13.0.0 | MIT-CMU | https://python-pillow.org | Photo blurring, annotation, icon generation |
| numpy | 2.4.6 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | https://numpy.org | Arrays |
| pandas | 3.1.2 | BSD-3-Clause | https://pandas.pydata.org | Evaluation tables |
| matplotlib | 3.11.2 | Matplotlib licence (PSF-style) | https://matplotlib.org | Evaluation figures |
| httpx | 0.29.0 | BSD-3-Clause | https://github.com/encode/httpx | API tests (FastAPI test client) |
| streamlit | 1.68.0 | Apache-2.0 | https://streamlit.io | Fallback demo app (`app/streamlit_app.py`) |

## Python (development)

| Package | Version | Licence | Link | How we use it |
|---|---|---|---|---|
| pytest | 9.2.0 | MIT | https://docs.pytest.org | Tests |
| pytest-cov | 7.1.0 | MIT | https://github.com/pytest-dev/pytest-cov | Coverage |
| ruff | 0.17.6 | MIT | https://docs.astral.sh/ruff | Lint and format |

## Voice (optional, `requirements-voice.txt`)

| Item | Version | Licence found | Link | How we use it |
|---|---|---|---|---|
| faster-whisper | 1.2.1 | MIT | https://github.com/SYSTRAN/faster-whisper | Local speech-to-text |
| ctranslate2 | 4.9.2 | MIT | https://opennmt.net | Inference engine under faster-whisper |
| av (PyAV) | 18.1.1 | BSD-3-Clause | https://github.com/PyAV-Org/PyAV | Audio decoding; its wheels bundle FFmpeg libraries, which are under the LGPL (dynamic libraries, unmodified) |
| onnxruntime | 1.32.0 | MIT | https://onnxruntime.ai | Voice-activity model of faster-whisper (installed, not enabled by us) |
| huggingface-hub | 2.6.0 | Apache-2.0 | https://github.com/huggingface/huggingface_hub | Downloads the model once to the local cache |
| tokenizers | 0.23.3 | Apache (classifier "Apache Software License") | https://github.com/huggingface/tokenizers | Whisper tokenizer |
| Whisper `small` weights, CTranslate2 conversion `Systran/faster-whisper-small` | model card | `license: mit` (model card README) | https://huggingface.co/Systran/faster-whisper-small | Default model, downloaded on first use, never committed |
| Whisper `medium`, `Systran/faster-whisper-medium` | model card | not read (no README in our local cache; only the model files were downloaded) | https://huggingface.co/Systran/faster-whisper-medium | Comparison run in `eval/audio_eval.py` only |
| Original OpenAI Whisper weights (`openai/whisper-small`) | model card | `license: apache-2.0` on the Hugging Face card (OpenAI's GitHub repository states MIT; not checked here) | https://huggingface.co/openai/whisper-small | Source of the converted weights |

## Local LLM (optional)

| Item | Version | Licence found | Link | How we use it |
|---|---|---|---|---|
| Ollama | 0.40.21 (`ollama --version`) | MIT according to the project's repository; the Windows install has no licence file to read, so not verified locally. Installed separately, not redistributed | https://ollama.com | Local LLM server |
| Qwen2.5 3B (`qwen2.5:3b`, Q4) | Ollama tag | **Qwen RESEARCH LICENSE AGREEMENT**, non-commercial (`ollama show qwen2.5:3b --license`) | https://huggingface.co/Qwen/Qwen2.5-3B-Instruct | Optional rewording of the decision and the chat's field reading; never decides |

## Web app (`web/package.json`)

| Package | Version | Licence (package.json) | Link | How we use it |
|---|---|---|---|---|
| react, react-dom | 19.3.1 | MIT | https://github.com/react/react | UI |
| @carbon/react | 1.122.1 | Apache-2.0 | https://github.com/carbon-design-system/carbon | Carbon components |
| @carbon/styles | 1.121.0 | Apache-2.0 | https://github.com/carbon-design-system/carbon | Carbon styles and tokens |
| @carbon/icons-react | 11.93.0 | Apache-2.0 | https://github.com/carbon-design-system/carbon | Icons |
| @carbon/charts-react (and @carbon/charts) | 1.27.28 | Apache-2.0 | https://github.com/carbon-design-system/carbon-charts | Evaluation charts |
| d3 | 7.9.2 | ISC | https://github.com/d3/d3 | Under Carbon Charts |
| @ibm/plex-sans | 2.0.0 | OFL-1.1 (SIL Open Font License) | https://github.com/ibm/plex | IBM Plex Sans, served from the build (no font CDN) |
| @ibm/plex-mono | 2.5.0 | OFL-1.1 | https://github.com/ibm/plex | IBM Plex Mono |
| vite | 8.4.2 | MIT | https://github.com/vitejs/vite | Build tool (dev) |
| @vitejs/plugin-react | 6.3.1 | MIT | https://github.com/vitejs/vite-plugin-react | Build (dev) |
| typescript | 5.9.3 | Apache-2.0 | https://github.com/microsoft/TypeScript | Type checking (dev) |
| sass | 1.109.0 | MIT | https://github.com/sass/dart-sass | Styles (dev) |
| @types/react, @types/react-dom | 19.3.3, 19.3.0 | MIT | https://github.com/DefinitelyTyped/DefinitelyTyped | Types (dev) |

The Carbon and Plex packages declare a `postinstall` script for `@ibm/telemetry-js` (IBM's
install-time usage telemetry). `web/.npmrc` sets `ignore-scripts=true`, so it never runs here, and
the built app makes no third-party calls.

## Data and assets

| Item | Licence | How we use it |
|---|---|---|
| VehiDE (Kaggle, hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection) | Apache 2.0 (Kaggle page) | Fine-tuning and testing the detector; 3 demo photo claims; never committed; plate stamp blurred wherever a photo is shown |
| COCO-pretrained `yolo11s.pt` (Ultralytics) | AGPL-3.0 (Ultralytics) | Starting point of the fine-tuning; not committed (`/*.pt` is gitignored) |
| Synthetic claims, policies, estimates and voice clips (`data/`) | Made by the team for the hackathon | Demo, tests, evaluation; no real people |
| Windows text-to-speech voices (Microsoft Hortense, Microsoft Zira) | Part of Windows | Generated the 4 synthetic clips in `data/demo-audio/` |
| VeriClaim logo files (`web/src/assets/brand/`) | The team's own logo | Header, favicon, team README |
| AXA, Centrale Casablanca and SecDojo logos | Trademarks of their owners | Event credit only, unmodified |
