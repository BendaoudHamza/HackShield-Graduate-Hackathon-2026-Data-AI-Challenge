"""Zero-friction environment bootstrap: deps, YOLO check, SQLite init, optional Ollama pull."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import subprocess
import sys
from pathlib import Path

import httpx

from backend.config import (
    get_ollama_base_url,
    get_ollama_embed_model,
    get_ollama_llm_model,
    get_yolo_model_path,
)
from backend.orchestrator import process_claim
from backend.reasoning.llm_client import fetch_ollama_models
from backend.storage import VeriClaimStorage

logger = logging.getLogger("vericlaim.bootstrap")
_REPO_ROOT = Path(__file__).resolve().parent.parent
_SYNTHETIC_DIR = _REPO_ROOT / "data" / "synthetic-dataset"
_SYNTHETIC_CLAIMS_PATH = _SYNTHETIC_DIR / "claims.json"


def install_requirements() -> None:
    req_path = _REPO_ROOT / "requirements.txt"
    print(f"[bootstrap] Installing dependencies from {req_path}...")
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "-r", str(req_path)],
        check=True,
    )


def _pull_single_model(base_url: str, model: str) -> str:
    """Stream-pull one Ollama model and return a status string."""
    print(f"[bootstrap] Pulling missing Ollama model: {model} ...", flush=True)
    try:
        with httpx.stream(
            "POST",
            f"{base_url}/api/pull",
            json={"model": model, "stream": True},
            timeout=httpx.Timeout(connect=3.0, read=120.0, write=10.0, pool=5.0),
        ) as resp:
            if resp.status_code != 200:
                print(
                    f"[bootstrap] Pull returned HTTP {resp.status_code} for {model}.",
                    flush=True,
                )
                return f"error_http_{resp.status_code}"
            last_status = ""
            for line in resp.iter_lines():
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if chunk.get("error"):
                    print(f"[bootstrap] Pull error for {model}: {chunk['error']}", flush=True)
                    return f"error: {chunk['error']}"
                st = str(chunk.get("status", ""))
                if st and st != last_status and not st.startswith("pulling "):
                    print(f"[bootstrap] {model}: {st}", flush=True)
                    last_status = st
            print(f"[bootstrap] Pulled {model} cleanly.", flush=True)
            return "pulled"
    except httpx.RequestError as exc:
        print(f"[bootstrap] Failed to pull {model}: {exc}", flush=True)
        return "error"


def pull_missing_models(models: list[str]) -> dict[str, str]:
    """Pull missing Ollama models cleanly without failing if Ollama is offline."""
    base_url = get_ollama_base_url()
    pulled = fetch_ollama_models(base_url)
    if pulled is None:
        print(f"[bootstrap] Ollama not reachable at {base_url}; continuing in offline-safe mode.")
        return {m: "ollama_unreachable" for m in models}

    statuses: dict[str, str] = {}
    for model in models:
        if model in pulled or (":" not in model and f"{model}:latest" in pulled):
            print(f"[bootstrap] Model already available: {model}")
            statuses[model] = "present"
            continue
        statuses[model] = _pull_single_model(base_url, model)
    return statuses


async def _seed_official_offline(storage: VeriClaimStorage) -> int:
    claims = json.loads(_SYNTHETIC_CLAIMS_PATH.read_text(encoding="utf-8"))
    for claim in claims:
        store, result = await process_claim(
            claim,
            base_dir=_SYNTHETIC_DIR,
            storage=storage,
            offline=True,
        )
        storage.save_claim_run(claim, store, result, mode="offline")
    return len(claims)


def run_bootstrap(
    *,
    install_deps: bool = False,
    pull: bool = False,
    models: list[str] | None = None,
    seed: bool = False,
) -> dict[str, object]:
    """Initialize SQLite store, verify ONNX model, and optionally pull models or seed claims."""
    if install_deps:
        install_requirements()

    yolo_path = get_yolo_model_path()
    yolo_ok = yolo_path.is_file()
    if yolo_ok:
        print(f"[bootstrap] YOLOv8n ONNX ready: {yolo_path}")
    else:
        print(f"[bootstrap] WARNING: YOLO ONNX model missing at {yolo_path}")

    storage = VeriClaimStorage()
    storage.init_db()
    print(f"[bootstrap] SQLite initialized at {storage.db_path}")

    pull_status: dict[str, str] = {}
    if pull:
        target_models = models or [get_ollama_llm_model(), get_ollama_embed_model()]
        # Deduplicate while preserving order
        deduped = list(dict.fromkeys(m.strip() for m in target_models if m.strip()))
        pull_status = pull_missing_models(deduped)

    seeded_count = 0
    if seed:
        existing = storage.list_claims()
        if not existing:
            seeded_count = asyncio.run(_seed_official_offline(storage))
            print(f"[bootstrap] Seeded {seeded_count} official synthetic claims (offline).")
        else:
            print(f"[bootstrap] SQLite queue already has {len(existing)} claims; skipping seed.")

    return {
        "yolo_ready": yolo_ok,
        "db_path": str(storage.db_path),
        "pull_status": pull_status,
        "seeded_count": seeded_count,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bootstrap VeriClaim local runtime.")
    parser.add_argument("--install-deps", action="store_true", help="Install requirements.txt")
    parser.add_argument("--pull", action="store_true", help="Pull missing Ollama models")
    parser.add_argument(
        "--models",
        help=(
            "Comma-separated Ollama models to pull "
            "(defaults to OLLAMA_LLM_MODEL,OLLAMA_EMBED_MODEL)."
        ),
    )
    parser.add_argument(
        "--seed",
        action="store_true",
        help="Seed the 4 official synthetic claims in offline mode if DB is empty.",
    )
    args = parser.parse_args(argv)
    model_list = [m.strip() for m in args.models.split(",")] if args.models else None
    run_bootstrap(
        install_deps=args.install_deps,
        pull=args.pull,
        models=model_list,
        seed=args.seed,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
