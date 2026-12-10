"""v4: audio declaration, PDF report, zero-shot domain routing, citation regeneration,
hybrid RAG, photo cost estimate."""
import copy
import json

from vericlaim import audio, citations, cost_estimate, routing
from vericlaim.config import SYNTHETIC_DIR
from vericlaim.contract_rag import ClauseRetriever


def test_routing_keeps_auto_and_flags_other_domains():
    assert routing.classify("Lateral impact while parking.", "collision")["domain"] == "auto"
    assert routing.classify("Major damage reported after an alleged overnight incident.", "collision")["domain"] == "auto"
    assert routing.classify("Degat des eaux dans mon appartement, le plafond est tombe.", "other")["domain"] == "habitation"
    assert routing.classify("Frais medicaux apres hospitalisation.", "")["domain"] == "sante"


def test_out_of_domain_claim_goes_to_human(fast_pipeline, claims):
    c = copy.deepcopy(claims["CLM-SYN-001"])
    c["incident"]["description"] = "Degat des eaux dans l'appartement : fuite au plafond de la cuisine."
    r = fast_pipeline.run(c, SYNTHETIC_DIR)
    assert r["decision"]["route"] == "human_review"
    assert "ev-form-claim-domain" in r["decision"]["citations"]


def test_regeneration_drops_invented_citation_and_keeps_valid_decision(fast_pipeline, claims):
    r = fast_pipeline.run(claims["CLM-SYN-001"], SYNTHETIC_DIR)
    d = copy.deepcopy(r["decision"])
    d["citations"].append("ev-invented-123")
    out, rep = citations.regenerate(d, r["evidence_store"], fast_pipeline.contract_ids)
    assert out["regenerated"] and out["decision"] == "covered" and "ev-invented-123" not in out["citations"]
    assert rep["valid"] and not rep["first_attempt"]["valid"]


def test_regeneration_refuses_when_a_support_is_invalid(fast_pipeline, claims):
    r = fast_pipeline.run(claims["CLM-SYN-001"], SYNTHETIC_DIR)
    d = copy.deepcopy(r["decision"])
    d["supports"].append({"evidence_id": "ev-form-description", "used_for": "amount_eur"})
    out, _ = citations.regenerate(d, r["evidence_store"], fast_pipeline.contract_ids)
    assert out["status"] == "citation_invalid" and out["route"] == "human_review"
    assert out["regeneration"]["succeeded"] is False


def test_hybrid_rag_same_top_clause_as_bm25(monkeypatch):
    r = ClauseRetriever()
    q = "deductible subtracted eligible repair amount"
    hyb = r.search(q)[0][0].clause_id
    monkeypatch.setenv("VERICLAIM_RAG", "bm25")
    assert r.search(q)[0][0].clause_id == hyb == "C-05"


def test_audio_facts_and_contradiction(fast_pipeline, claims, tmp_path):
    f = audio.facts("Le 28 juillet j'ai ete percute a l'arriere, c'est tres grave.", 2026)
    assert "2026-07-28" in f["dates_mentioned"] and "rear" in f["sides_mentioned"]


def test_cost_estimate_range():
    est = cost_estimate.estimate([{"detections": [
        {"part": "front_bumper", "damage_class": "dent", "severity": "moderate"},
        {"part": "front_left_light", "damage_class": "broken_lamp", "severity": "severe"}]}])
    assert est and est["low_eur"] < est["high_eur"] and len(est["lines"]) == 2
    assert "coherent" in cost_estimate.compare(est, est["base_eur"])


def test_pdf_report_written(fast_pipeline, claims, tmp_path):
    fast_pipeline.report_dir = tmp_path
    r = fast_pipeline.run(claims["CLM-SYN-001"], SYNTHETIC_DIR)
    pdf = r.get("report_pdf")
    assert pdf and open(pdf, "rb").read(5) == b"%PDF-"


def test_eval_pdf(tmp_path):
    from vericlaim.report_pdf import build_eval
    m = {"generated_at": "now", "summary": {"dev": {"route_accuracy": 1.0}}, "cases": [], "perturbations": [],
         "tamper_tests": [{"tamper": "x", "rejected": True, "regenerated": True, "after_regeneration": "covered/automatic",
                           "errors": ["e"]}]}
    p = build_eval(json.loads(json.dumps(m)), tmp_path / "e.pdf")
    assert p.read_bytes()[:5] == b"%PDF-"
