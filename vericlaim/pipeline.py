"""Deterministic orchestrator (code, not an LLM, decides the steps).

  1 validate (ingest)  ->  2 specialists in parallel (form | documents | images | policy)
  -> 3 EvidenceStore (schema-validated)  ->  4 consistency  ->  5 fraud  -> contract RAG
  -> 6 blind arbiter (store dict only)  ->  7 citation check  ->  decision + draft letter

Every stage is timed and persisted; a failing stage yields an explicit error state and the
case stays in the database with everything computed so far.
"""
from __future__ import annotations

import copy
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from . import agents, arbiter, audio, citations, consistency, cost_estimate, duplicates, fraud, letter
from .config import POLICIES_PATH
from .contract_rag import ClauseRetriever, retrieve_into_store
from .doc_classifier import DocumentClassifierService, get_service
from .evidence_store import EvidenceStore
from .ingest import validate_claim
from .storage import CaseStore
from .vision import DamageAnalyzer, get_analyzer


def load_policies(path: Path = POLICIES_PATH) -> dict[str, dict]:
    return {p["policy_id"]: p for p in json.loads(path.read_text(encoding="utf-8"))}


class Pipeline:
    def __init__(self, classifier: DocumentClassifierService | None = None, analyzer: DamageAnalyzer | None = None,
                 policies: dict[str, dict] | None = None, case_store: CaseStore | None = None,
                 retriever: ClauseRetriever | None = None, cross_check_documents: bool = True,
                 extractors=None, verify: bool = True, report_dir: Path | None = None):
        self.clf = classifier or get_service()
        self.analyzer = analyzer or get_analyzer()
        self.policies = policies if policies is not None else load_policies()
        self.cases = case_store
        self.retriever = retriever or ClauseRetriever()
        self.contract_ids = {c.clause_id for c in self.retriever.clauses}
        self.cross_check = cross_check_documents
        self.verify = verify
        from .config import ROOT
        self.report_dir = Path(report_dir) if report_dir else Path(os.environ.get("VERICLAIM_REPORT_DIR", ROOT / "var" / "reports"))
        if extractors is None:
            from .extractors import Extractors
            extractors = Extractors(use_vlm=os.environ.get("VERICLAIM_DOCAI", "auto") != "off")
        self.extractors = extractors

    def _write_report(self, result: dict) -> None:
        """Final step: the PDF decision file (dossier de decision) - see report_pdf.py."""
        if os.environ.get("VERICLAIM_PDF", "on") == "off":
            return
        t = time.perf_counter()
        result["report_pdf"] = _write_report_impl(result, self.report_dir)
        result.setdefault("timings_ms", {})["report_pdf"] = round((time.perf_counter() - t) * 1000, 1)

    def _log(self, cid, stage, status, detail=None):
        if self.cases:
            self.cases.event(cid, stage, status, detail)

    def run(self, claim: dict[str, Any], base_dir: str | Path, annotate_dir: Path | None = None,
            progress=None) -> dict[str, Any]:
        t_all = time.perf_counter()
        timings: dict[str, float] = {}
        cid = str(claim.get("claim_id") or "UNKNOWN")
        result: dict[str, Any] = {"claim_id": cid, "status": "running", "stages": {}}

        def stage(name):
            class _T:
                def __enter__(s):
                    s.t = time.perf_counter()

                def __exit__(s, *a):
                    timings[name] = round((time.perf_counter() - s.t) * 1000, 1)
            return _T()

        # 1 - validate
        with stage("ingest"):
            rep = validate_claim(claim, base_dir)
        result["stages"]["ingest"] = rep.to_dict()
        self._log(cid, "ingest", rep.status, rep.to_dict())
        if rep.status == "invalid_input":
            result.update(status="invalid_input", decision={
                "claim_id": cid, "decision": "undetermined", "route": "human_review", "status": "invalid_input",
                "fraud_score": None, "fraud_risk": "unknown", "fraud_signals": [], "eligible_amount_eur": None,
                "citations": [], "confidence": 0.0, "needs_human_review": True,
                "explanation": "Dossier entrant invalide : " + "; ".join(rep.errors)})
            result["timings_ms"] = timings
            self._write_report(result)
            if self.cases:
                self.cases.save(cid, "invalid_input", claim, result, base_dir=base_dir)
            return result

        store = EvidenceStore(cid)
        # 2 - specialists in parallel (each reads its own raw files, writes evidences).
        # Threads and not processes: most of the time is spent inside OCR / ONNX / torch calls
        # that release the GIL, and the store is shared in memory (it has its own lock).
        # A dossier with photo + constat + quote takes about the time of the slowest agent
        # (vision or OCR) instead of the sum.
        with stage("specialists"):
            with ThreadPoolExecutor(max_workers=5) as pool:
                futs = {
                    "form": pool.submit(agents.form_agent, claim, store),
                    "policy": pool.submit(agents.policy_agent, self.policies.get(claim["policy_id"]), store,
                                          claim["policy_id"]),
                    "documents": pool.submit(agents.document_agent, rep.attachments, store, self.clf, self.cross_check),
                    "images": pool.submit(agents.image_agent, rep.attachments, store, self.analyzer, annotate_dir),
                    "audio": pool.submit(audio.audio_agent, rep.attachments, store, claim["incident"].get("date")),
                }
                # Missing pieces are written while the agents run: they are facts too ("no quote
                # provided"), and the arbiter must see them to ask for the document (rule R3).
                agents.missing_evidence(rep.missing, store)
                outputs, errors = {}, {}
                for k, f in futs.items():
                    try:
                        outputs[k] = f.result()
                    except Exception as exc:  # a specialist failure is an explicit, observable state
                        errors[k] = f"{type(exc).__name__}: {exc}"
        result["stages"]["specialists"] = {"documents": outputs.get("documents"), "images": outputs.get("images"),
                                           "audio": outputs.get("audio"), "errors": errors}
        self._log(cid, "specialists", "error" if errors else "ok", {"errors": errors})
        # If one specialist crashed we do NOT decide on partial evidence: a decision without the
        # quote check could pay a fraudulent quote. The case is saved with what was computed.
        if errors:
            result.update(status="extraction_failed", decision={
                "claim_id": cid, "decision": "undetermined", "route": "human_review", "status": "extraction_failed",
                "fraud_score": None, "fraud_risk": "unknown", "fraud_signals": [], "eligible_amount_eur": None,
                "citations": [], "confidence": 0.0, "needs_human_review": True,
                "explanation": "Echec d'un specialiste : " + "; ".join(f"{k}: {v}" for k, v in errors.items())})
            result["evidence_store"] = store.to_dict()
            result["timings_ms"] = timings
            self._write_report(result)
            if self.cases:
                self.cases.save(cid, "extraction_failed", claim, result, base_dir=base_dir)
            return result

        # 3b - document AI + cross-document verification (constat, devis, contract, photos)
        report = None
        if self.verify:
            with stage("verification"):
                try:
                    report = agents.verification_agent(claim, rep.attachments, self.policies.get(claim["policy_id"]),
                                                       outputs.get("images") or [], store, self.extractors, progress)
                except Exception as exc:  # noqa: BLE001 - never lose the case because of the verifier
                    report = {"status": "NEEDS_REVIEW", "score": None, "error": f"{type(exc).__name__}: {exc}",
                              "findings": [], "recommended_actions": ["Verification automatique en echec : revue manuelle."]}
                    self._log(cid, "verification", "error", report["error"])
            result["verification"] = report

        # 3c - reused photos across dossiers (case database). Runs before consistency so the
        # `photo_reused` evidence is turned into a finding like any other contradiction.
        with stage("duplicates"):
            try:
                result["reused_photos"] = duplicates.check(claim, Path(base_dir), store, self.cases)
            except Exception as exc:  # noqa: BLE001 - never block a case on this check
                self._log(cid, "duplicates", "error", f"{type(exc).__name__}: {exc}")
        # 4 - consistency, 5 - fraud (store only)
        with stage("consistency"):
            store.findings = consistency.run_checks(store)
            if report:
                store.findings += agents.verification_findings(report)
            store.consistency = consistency.summarize(store.findings)
            ce, dv = store.get("ev-image-cost-estimate"), next(
                (e for e in store._ev.values() if e.evidence_id.startswith("ev-pdf-estimate-amount")), None)
            if ce:
                result["cost_estimate"] = {"low_eur": ce.attributes["estimate_low_eur"],
                                           "high_eur": ce.attributes["estimate_high_eur"],
                                           "lines": ce.attributes["lines"]}
                result["cost_comparison"] = cost_estimate.compare(
                    {"low_eur": ce.attributes["estimate_low_eur"], "high_eur": ce.attributes["estimate_high_eur"]},
                    dv.attributes.get("amount_eur") if dv else None)
        with stage("fraud"):
            fr = fraud.score(store.findings)
            store.fraud = {"score": fr["score"], "signals": [f"{s['code']}: {s['message']}" for s in fr["signals"]]}
        with stage("contract_rag"):
            rag_log = retrieve_into_store(store, self.retriever)
        result["stages"]["contract_rag"] = rag_log

        # 3 - schema validation of the store (invalid output is rejected, observable)
        schema_errors = store.validate()
        if schema_errors:
            self._log(cid, "evidence_store", "invalid", schema_errors)
            result.update(status="invalid_output", evidence_store=store.to_dict(), decision={
                "claim_id": cid, "decision": "undetermined", "route": "human_review", "status": "invalid_output",
                "citations": [], "fraud_score": None, "fraud_risk": "unknown", "fraud_signals": [],
                "eligible_amount_eur": None, "confidence": 0.0, "needs_human_review": True,
                "explanation": "EvidenceStore non conforme au schema : " + "; ".join(schema_errors[:5])})
            self._write_report(result)
            if self.cases:
                self.cases.save(cid, "invalid_output", claim, result, base_dir=base_dir)
            return result

        # 6 - blind arbiter: receives a JSON round-tripped copy, nothing else. The round trip
        # strips every Python object (paths, file handles, Evidence instances): the arbiter can
        # only reason on what was written in the store, which is what makes it auditable.
        blind_input = json.loads(json.dumps(store.to_dict()))
        with stage("arbiter"):
            raw_decision = arbiter.decide(copy.deepcopy(blind_input), fr)
        # 7 - citation check
        with stage("citation_check"):
            # One regeneration only: a second invalid output goes to a human instead of looping.
            decision, cit = citations.regenerate(raw_decision, blind_input, self.contract_ids)
        schema_err = validate_decision(compact_decision({"decision": decision}))
        if schema_err:
            self._log(cid, "decision_schema", "invalid", schema_err)
            decision = {**citations.enforce(decision, {"valid": False, "errors": schema_err}), "status": "invalid_output"}
        decision["fraud_detail"] = fr
        result.update(status="done", evidence_store=blind_input, decision=decision, citation_check=cit,
                      letter=letter.draft(decision))
        timings["total"] = round((time.perf_counter() - t_all) * 1000, 1)
        result["timings_ms"] = timings
        self._write_report(result)
        self._log(cid, "decision", decision.get("status", "ok"),
                  {"route": decision["route"], "decision": decision["decision"]})
        if self.cases:
            self.cases.save(cid, "done", claim, result, base_dir=base_dir)
        return result


_DECISION_SCHEMA = None


def _write_report_impl(result: dict, folder: Path) -> str | None:
    try:
        from .report_pdf import build
        import re
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", str(result.get("claim_id")))
        return str(build(result, folder / f"{safe}.pdf"))
    except Exception as exc:  # noqa: BLE001 - the PDF is an export, never a reason to lose the case
        result["report_error"] = f"{type(exc).__name__}: {exc}"
        return None


def validate_decision(d: dict[str, Any]) -> list[str]:
    import jsonschema

    from .config import ROOT
    global _DECISION_SCHEMA
    if _DECISION_SCHEMA is None:
        _DECISION_SCHEMA = json.loads((ROOT / "contracts" / "decision.schema.json").read_text("utf-8"))
    v = jsonschema.Draft202012Validator(_DECISION_SCHEMA)
    return [f"{'/'.join(map(str, e.path))}: {e.message}" for e in v.iter_errors(d)]


def compact_decision(result: dict[str, Any]) -> dict[str, Any]:
    """The minimal output format required by RESULTS_EXPECTATIONS.md."""
    d = result["decision"]
    keys = ("claim_id", "decision", "route", "fraud_score", "fraud_risk", "fraud_signals", "eligible_amount_eur",
            "citations", "confidence", "needs_human_review", "explanation", "status")
    return {k: d.get(k) for k in keys}
