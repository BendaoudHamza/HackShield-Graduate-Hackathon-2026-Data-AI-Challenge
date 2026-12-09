"""Tests perturbes demandes par EVALUATOR_GUIDE.md : piece supprimee, date modifiee,
fichier illisible... Le systeme doit expliquer son echec et rester exploitable."""

from vericlaim.models import ErrorState


def states(decision):
    return {e.state for e in decision.errors}


def test_missing_estimate_goes_to_human_review(pipeline, make_claim):
    d = pipeline.run_file(make_claim(attachments=["damage-left-side.svg"])).decision
    assert d.route == "human_review" and d.decision == "undetermined"
    assert "C-03" in d.citations


def test_attachment_file_deleted(pipeline, make_claim):
    d = pipeline.run_file(make_claim(attachments=["damage-left-side.svg", "absent.txt"])).decision
    assert ErrorState.INVALID_INPUT in states(d)
    assert d.route == "human_review"
    assert any("absent.txt" in e.message for e in d.errors)


def test_incident_date_moved_after_estimate(pipeline, make_claim):
    d = pipeline.run_file(make_claim({"incident": {"date": "2026-11-30"}})).decision
    assert d.route == "fraud_review"
    assert "C-04" in d.citations


def test_incident_outside_policy_period(pipeline, make_claim):
    d = pipeline.run_file(make_claim({"incident": {"date": "2025-06-01"}})).decision
    assert d.decision == "not_covered" and "C-01" in d.citations
    assert "ev-policy-period" in d.citations


def test_unreadable_image(pipeline, make_claim):
    path = make_claim(attachments=["photo.jpg", "repair-estimate.txt"], files={"photo.jpg": b"\xff\xd8garbage"})
    d = pipeline.run_file(path).decision
    assert ErrorState.LOW_QUALITY in states(d)
    assert d.route == "human_review"


def test_too_small_photo_is_low_quality(pipeline, make_claim, tmp_path):
    from PIL import Image

    Image.new("RGB", (64, 64), (120, 120, 120)).save(tmp_path / "tiny.png")
    d = pipeline.run_file(make_claim(attachments=["tiny.png", "repair-estimate.txt"])).decision
    assert any(e.state == ErrorState.LOW_QUALITY and "resolution" in e.message for e in d.errors)
    assert d.route == "human_review"


def test_empty_document(pipeline, make_claim):
    path = make_claim(attachments=["damage-left-side.svg", "vide.txt"], files={"vide.txt": ""})
    d = pipeline.run_file(path).decision
    assert ErrorState.LOW_QUALITY in states(d)
    assert d.route == "human_review"


def test_partial_extraction(pipeline, make_claim):
    path = make_claim(attachments=["damage-left-side.svg", "devis.txt"],
                      files={"devis.txt": "DEVIS DE REPARATION\nZone: portiere avant gauche\nSans montant indique."})
    d = pipeline.run_file(path).decision
    assert ErrorState.EXTRACTION_FAILED in states(d)
    assert d.route == "human_review"


def test_unsupported_file_type(pipeline, make_claim):
    path = make_claim(attachments=["damage-left-side.svg", "repair-estimate.txt", "audio.xyz"],
                      files={"audio.xyz": b"\x00\x01"})
    d = pipeline.run_file(path).decision
    assert any("non supporte" in e.message for e in d.errors)


def test_invalid_json(pipeline, tmp_path):
    p = tmp_path / "broken.json"
    p.write_text("{ not json", encoding="utf-8")
    res = pipeline.run_file(p)
    assert res.decision.status == "invalid_input"
    assert res.decision.route == "human_review"
    assert res.evidence_store is None


def test_missing_claim_id(pipeline, tmp_path):
    p = tmp_path / "c.json"
    p.write_text('{"incident": {"date": "2026-11-17"}}', encoding="utf-8")
    assert pipeline.run_file(p).decision.status == "invalid_input"


def test_unknown_policy(pipeline, make_claim):
    d = pipeline.run_file(make_claim({"policy_id": "POL-INCONNUE"})).decision
    assert d.status == "invalid_input" and d.route == "human_review"


def test_agent_crash_is_contained(pipeline, make_claim, monkeypatch):
    from vericlaim.agents import image_agent

    def boom(_):
        raise RuntimeError("modele indisponible")

    monkeypatch.setattr(image_agent, "run", boom)
    res = pipeline.run_file(make_claim())
    assert any(t.step == "image_agent" and t.status == "failed" for t in res.trace)
    assert ErrorState.EXTRACTION_FAILED in states(res.decision)
    assert res.decision.route == "human_review"


def test_unextracted_estimate_zone_blocks_automatic_acceptance(pipeline, make_claim):
    """Regression CLM-TEST-032/049 : zone du devis non lue -> le controle des zones ne
    s'execute pas -> aucune acceptation automatique."""
    devis = "DEVIS DE REPARATION\nTravaux sur element non precise\nMontant total TTC: 1850 EUR\nDate du devis: 2026-11-18\n"
    res = pipeline.run_file(make_claim(attachments=["damage-left-side.svg", "devis.txt"], files={"devis.txt": devis}))
    assert res.evidence_store.consistency.checks["zone_image_estimate"] == "not_executed"
    assert res.decision.route == "human_review"
    assert any("non executable" in r.text for r in res.decision.reasons)


def test_all_essential_checks_run_on_clean_case(pipeline, make_claim):
    res = pipeline.run_file(make_claim())
    assert set(res.evidence_store.consistency.checks.values()) == {"passed"}
    assert res.decision.route == "automatic"
