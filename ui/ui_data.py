"""File loaders for the UI. The UI only reads precomputed files (ui/precompute.py, eval scripts); it never runs
the pipeline, so the demo is fast and shows exactly what was evaluated."""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
DEMO_INDEX = ROOT / "results" / "demo" / "index.json"
EVAL_DIR = ROOT / "results" / "eval"

DECISION_LABEL = {"covered": "Covered", "not_covered": "Not covered", "undetermined": "Undetermined"}
ROUTE_LABEL = {"automatic": "Automatic decision", "human_review": "Human review", "fraud_review": "Fraud review"}


@st.cache_data
def load_index() -> list[dict]:
    if DEMO_INDEX.is_file():
        return json.loads(DEMO_INDEX.read_text(encoding="utf-8"))
    cases = sorted((ROOT / "results" / "cases").glob("*/decision.json"))  # fallback: kit cases only
    return [{"claim_id": p.parent.name, "group": "kit", "title": "", "change": None, "expected": None,
             "path": p.parent.relative_to(ROOT).as_posix()} for p in cases]


@st.cache_data
def load_case(path: str) -> dict:
    d = ROOT / path
    letter = d / "letter_fr.md"
    return {
        "decision": json.loads((d / "decision.json").read_text(encoding="utf-8")),
        "store": json.loads((d / "evidence_store.json").read_text(encoding="utf-8")),
        "trace": json.loads((d / "trace.json").read_text(encoding="utf-8")),
        "letter": letter.read_text(encoding="utf-8") if letter.is_file() else None,
    }


@st.cache_data
def load_claim(row: dict) -> dict | None:
    """The incoming claim entry for an index row, with its attachments resolved: {"claim", "files": [(name, path)]}.

    Kit cases come from data/synthetic-dataset/claims.json, demo scenarios from the claims.json that
    ui/precompute.py wrote for them. Attachment paths are relative to that file's folder."""
    src = (ROOT / "data" / "synthetic-dataset" / "claims.json" if row.get("group") == "kit"
           else ROOT / "results" / "demo" / "_inputs" / "claims" / str(row.get("scenario")) / "claims.json")
    if not src.is_file():
        return None
    claim = next((c for c in json.loads(src.read_text(encoding="utf-8")) if c.get("claim_id") == row["claim_id"]),
                 None)
    if claim is None:
        return None
    files = [(Path(a).name, str((src.parent / a).resolve())) for a in claim.get("attachments", [])]
    return {"claim": claim, "files": files}


@st.cache_data
def load_eval() -> dict[str, dict[str, object]]:
    """{split: {file stem: parsed JSON}} for every results/eval/<split>/*.json."""
    out: dict[str, dict[str, object]] = {}
    for f in sorted(EVAL_DIR.glob("*/*.json")):
        try:
            out.setdefault(f.parent.name, {})[f.stem] = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
    return out
