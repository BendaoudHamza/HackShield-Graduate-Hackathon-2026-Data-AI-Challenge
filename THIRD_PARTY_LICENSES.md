# Third-party licenses and data provenance

This prototype uses the following third-party assets and dependencies. No third-party
data or model weights are committed to this repository.

## Datasets

| Asset | Source | License | Use |
|---|---|---|---|
| Synthetic claim pack | Provided by the hackathon organizers | Synthetic, fictional | Demonstration and evaluation |
| VehiDE | Kaggle `hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection` | Apache-2.0 (as stated on the dataset page) | Optional real-photo evaluation; downloaded locally, never committed |

VehiDE images and annotations stay under `data/vehide/`, which is gitignored.

## Models

| Asset | Source | License | Use |
|---|---|---|---|
| Our damage detector | Trained by the team on VehiDE (YOLO11n, 2,500 images, 20 epochs, CPU) | Weights trained by the team; dataset Apache-2.0 | Optional 7-class photo path; weights not committed |
| Public vehicle damage model v2 | Hugging Face `scythe410/vehicle-damage-detection-yolo` | Apache-2.0 | Optional two-class photo path; downloaded by `scripts/download_vision_model.py`, never committed |
| YOLO-World (`yolov8s-worldv2`) | Ultralytics assets | Zero-shot fallback | Optional photo path when no fine-tuned weights are configured |
| Multilingual MiniLM reranker | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | Apache-2.0 | Optional dense clause reranking |
| Whisper (via faster-whisper) | OpenAI model weights (MIT), faster-whisper (MIT), PyAV (BSD) | MIT / BSD | Local transcription of optional voice statements |
| gTTS | gTTS package | MIT | Development only: generates the synthetic French voice fixture |

## Software

| Dependency | License |
|---|---|
| Python, Pydantic, FastAPI, Streamlit, pypdf, rank-bm25, httpx | MIT / BSD / Apache-2.0 (per package) |
| Report tooling: Matplotlib, Pillow, python-markdown | PSF / BSD / MIT (per package) |
| PDF rendering: headless Chrome/Chromium (build-time only) | BSD-style / Apache-2.0 components |
| python-multipart | Apache-2.0 |
| Ultralytics YOLO | AGPL-3.0 |
| PyTorch | BSD-3-Clause |

The Ultralytics runtime is used for local inference only. Any redistribution or
networked deployment of this prototype must review the AGPL-3.0 obligations of that
dependency.

## Privacy

All claim data in this repository is synthetic. No personal or real customer data is
used. Access tokens and API keys are kept in a local `.env` file that is gitignored.
