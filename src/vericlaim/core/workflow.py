"""Deterministic document workflow: Form + PDF + contractual RAG -> EvidenceStore."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from vericlaim import config
from vericlaim.agents.contract_reasoner import chunk_contract
from vericlaim.agents.form_agent import normalize_claim
from vericlaim.agents.pdf_agent import PDFAgent
from vericlaim.evidence.builder import build_evidence_store
from vericlaim.evidence.models import EvidenceStore
from vericlaim.intelligence.embeddings import HybridRetriever
from vericlaim.intelligence.rag import generate_answer

DOCUMENT_SUFFIXES = {".pdf", ".txt", ".md"}


def _write(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _form_result(raw: Any) -> dict[str, Any]:
    """Same shape as form_agent.extract_form for one claim object, without re-reading a file."""
    try:
        data = normalize_claim(raw).model_dump(mode="json")
    except ValueError as exc:
        return {"status": "invalid_input", "errors": [str(exc)]}
    return {"status": "validation_error" if data["validation_errors"] else "success",
            "data": data, "errors": data["validation_errors"]}


def _load_policies(path: str | Path | None) -> dict[str, dict]:
    # getattr: works even if config.py was not updated with POLICIES_PATH.
    default = getattr(config, "POLICIES_PATH", config.DATA_DIR / "synthetic-dataset" / "policies.json")
    p = Path(path) if path else default
    if not p.exists():
        return {}
    try:
        records = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return {r["policy_id"]: r for r in records if isinstance(r, dict) and r.get("policy_id")}


def _document_paths(raw: dict, base_dir: Path) -> list[Path]:
    """Attachments may be objects {"path": ...} or plain strings; images are left to Image Agent."""
    paths = []
    for item in raw.get("attachments") or []:
        rel = item if isinstance(item, str) else (item.get("path") if isinstance(item, dict) else None)
        if isinstance(rel, str) and rel.strip() and Path(rel).suffix.lower() in DOCUMENT_SUFFIXES:
            paths.append(base_dir / rel)
    return paths


def _run_claim(raw: Any, base_dir: Path, out: Path, chunks: list[dict], retriever: HybridRetriever | None,
               question: str | None, policies: dict[str, dict], use_llm: bool) -> dict[str, Any]:
    out.mkdir(parents=True, exist_ok=True)
    form = _form_result(raw)
    _write(out / "form-extraction.json", form)
    if not form.get("data"):
        return {"status": form["status"], "claim_id": None, "output_dir": str(out), "errors": form["errors"]}

    claim_id = form["data"]["claim_id"]
    docs = [PDFAgent().run(p) for p in _document_paths(raw, base_dir)]
    _write(out / "document-extraction.json", docs)
    _write(out / "contract-chunks.json", chunks)

    warnings: list[str] = []
    policy_id = form["data"]["policy_id"]["value"]
    policy = policies.get(policy_id) if policy_id else None
    if policy_id and policy is None:
        warnings.append(f"policy {policy_id} not found in policies.json; policy evidence skipped")

    rag = None
    if question and retriever is not None:
        hits = retriever.search(question, k=5)
        rag = generate_answer(question, hits, policy_facts={**form["data"], "policy_record": policy}, use_llm=use_llm)
        _write(out / "rag-answer.json", {"question": question, "retrieved": hits, "answer": rag})

    store = build_evidence_store(form, docs, rag_result=rag, policy_record=policy)
    try:
        EvidenceStore.model_validate(store)
    except ValidationError as exc:
        return {"status": "extraction_failed", "claim_id": claim_id, "output_dir": str(out),
                "errors": [f"EvidenceStore schema error: {exc.error_count()} issue(s)"]}
    _write(out / "evidence-store.json", store)
    return {"status": form["status"], "claim_id": claim_id, "output_dir": str(out), "documents": docs,
            "rag": rag, "evidence_count": len(store["evidences"]), "warnings": warnings,
            "errors": form["errors"], "evidence_store": str(out / "evidence-store.json")}


def run_document_workflow(claim_path, contract_path=None, question=None, output_dir=None, *,
                          policies_path=None, use_llm: bool = True) -> dict[str, Any]:
    claim_path = Path(claim_path)
    out = Path(output_dir or config.OUTPUT_DIR / "demo")
    try:
        raw = json.loads(claim_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"status": "invalid_input", "errors": [f"Cannot read claim file {claim_path}: {exc}"]}
    try:
        chunks = chunk_contract(Path(contract_path or config.CONTRACT_PATH))
    except OSError as exc:
        return {"status": "invalid_input", "errors": [f"Cannot read contract: {exc}"]}

    retriever = HybridRetriever(chunks) if (question and chunks) else None
    policies = _load_policies(policies_path)
    base = claim_path.parent

    if isinstance(raw, dict):
        return _run_claim(raw, base, out, chunks, retriever, question, policies, use_llm)
    if not isinstance(raw, list) or not raw:
        return {"status": "invalid_input", "errors": ["Expected a claim object or a non-empty array of claims"]}

    results = []
    for index, record in enumerate(raw):
        cid = record.get("claim_id") if isinstance(record, dict) else None
        folder = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(cid)) if cid else f"record-{index}"
        results.append(_run_claim(record, base, out / folder, chunks, retriever, question, policies, use_llm))
    ok = all(r["status"] in {"success", "validation_error"} for r in results)
    return {"status": "success" if ok else "partial", "output_dir": str(out),
            "total_claims": len(raw), "claims": results}