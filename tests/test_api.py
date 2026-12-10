"""Web API (FastAPI TestClient): same decisions as the CLI, client-safe views, uploads, audit log."""

import hashlib
import io
import json
import re
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from api.main import create_app, demo  # demo: app/demo.py (api.main puts app/ on the path)
from vericlaim.config import DATA_DIR, RESULTS_DIR, SYNTHETIC_CLAIMS
from vericlaim.orchestrator import run_claim

from conftest import SYN_IDS

PHOTO_CLAIMS = DATA_DIR / "demo-photo-claims" / "claims.json"
PHO_001_PHOTO = DATA_DIR / "vehide" / "validation" / "validation" / "02012020_082354image536102.jpg"
CLIENT_KEYS = {
    "claim_id",
    "lang",
    "status",
    "title",
    "message",
    "policy_clauses",
    "policy_name",
    "policy_description",
    "payable_amount_eur",
    "documents_needed",
    "next_steps",
    "steps",
    "incident",
    "reviewed_by_a_person",
    "photo_findings",
    "letter_source",
    "notice",
    "letter",
}
LEAKS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"fraud",
        r"risk",
        r"risque",
        r"suspic",
        r"soup[cç]on",
        r"signal",
        r"score",
        r"indicator",
        r"\bev-",
        r"\bC-\d{2}\b",
        r"\bR\d_",
    )
]


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> TestClient:
    return TestClient(create_app(runtime_dir=tmp_path_factory.mktemp("runtime"), web_dist=None))


def _tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _assert_client_safe(view: dict) -> None:
    assert set(view) == CLIENT_KEYS
    text = json.dumps(view, ensure_ascii=False)
    for pattern in LEAKS:
        assert not pattern.search(text), f"client view leaks {pattern.pattern!r}: {text[:300]}"


# ---------------------------------------------------------------- same decisions as the CLI


@pytest.mark.parametrize("cid", SYN_IDS)
def test_run_matches_the_cli(client: TestClient, cid: str) -> None:
    api = client.post("/api/run", json={"claim_ref": cid}).json()
    cli = run_claim(SYNTHETIC_CLAIMS, claim_id=cid, out_root=None).decision.model_dump(mode="json")
    assert api["decision"] == cli
    assert api["citation_support"]["supported"] is True
    assert all(
        "data" not in a and a["url"].startswith(f"/api/attachments/{cid}/") for a in api["attachments"]
    )


@pytest.mark.skipif(not PHO_001_PHOTO.is_file(), reason="needs the VehiDE download")
def test_run_matches_the_cli_for_a_photo_claim(client: TestClient) -> None:
    api = client.post("/api/run", json={"claim_ref": "PHO-001"}).json()
    cli = run_claim(PHOTO_CLAIMS, claim_id="PHO-001", out_root=None).decision.model_dump(mode="json")
    assert api["decision"] == cli


@pytest.mark.skipif(not PHO_001_PHOTO.is_file(), reason="needs the VehiDE download")
def test_pho001_resolves_its_photo_when_vehide_is_on_this_machine(client: TestClient) -> None:
    """Regression guard for "02012020_082354image536102.jpg image · missing": with the VehiDE folder
    present, PHO-001's photo is found, read, served blurred, and the claim is covered automatically."""
    api = client.post("/api/run", json={"claim_ref": "PHO-001"}).json()
    photo = next(a for a in api["attachments"] if a["name"] == PHO_001_PHOTO.name)
    assert (photo["exists"], photo["readable"], photo["issue"], photo["kind"]) == (True, True, None, "image")
    assert (api["decision"]["decision"], api["decision"]["route"]) == ("covered", "automatic")
    served = client.get(photo["url"])
    assert served.status_code == 200 and served.headers["content-type"] == "image/jpeg"
    assert served.content != PHO_001_PHOTO.read_bytes()  # plate stamp blurred, never the raw file
    for name in ("client-view", "handler-view"):
        assert client.get(f"/api/claims/PHO-001/{name}").status_code == 200
    assert client.get("/api/claims/PHO-001/client-view").json()["status"] == "covered"
    for degrade in demo.DEGRADATIONS:  # degraded copies resolve it too (the photo is copied first)
        run = client.post("/api/run", json={"claim_ref": "PHO-001", "degrade": {degrade: True}}).json()
        assert any(a["name"] == PHO_001_PHOTO.name and a["exists"] for a in run["attachments"]), degrade


@pytest.mark.parametrize("ref", ["CLM-DEMO-001", "CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"])
def test_degradation_tiles_use_the_perturbation_expectations(client: TestClient, ref: str) -> None:
    """Each tile's "Expected" is eval/perturb.py's expectation for this claim, and every degradation
    run alone meets it (the audit page shows a check mark, never a warning, on the demo claims)."""
    from eval.perturb import _expectations

    base = client.post("/api/run", json={"claim_ref": ref}).json()
    assert set(base["degradation_expectations"]) == set(demo.DEGRADATIONS)
    assert base["degradation_basis"] == "label" and base["degradation_check"] == {}
    claim = demo.get_claim(ref)
    for key, exp in base["degradation_expectations"].items():
        if exp is None:
            continue
        if key != "shift_date":  # its expectation also depends on the moved date
            direct = _expectations(demo.PERTURB_KIND[key], claim.expected, None, None)
            assert exp == {k: v for k, v in direct.__dict__.items() if v}, key
        run = client.post("/api/run", json={"claim_ref": ref, "degrade": {key: True}}).json()
        assert run["degradation_check"] == {key: {"met": True, "reasons": []}}, (key, run["decision"])
        assert set(run["degradation_notes"]) == {key} and run["degradation_notes"][key]


def test_degradation_notes_are_keyed_with_several_on(client: TestClient) -> None:
    on = {"shift_date": True, "inflate_amount": True}
    run = client.post("/api/run", json={"claim_ref": "CLM-SYN-001", "degrade": on}).json()
    assert run["degradation_notes"]["shift_date"].startswith("Incident date")
    assert run["degradation_notes"]["inflate_amount"].startswith("Declared amount")
    assert set(run["degradation_check"]) == set(on)


def test_the_audit_lists_all_five_specialist_agents(client: TestClient) -> None:
    run = client.post("/api/run", json={"claim_ref": "CLM-SYN-001"}).json()
    assert [a["agent"] for a in run["agents"]] == ["form", "document", "image", "policy", "audio"]
    audio = next(a for a in run["trace"]["agents"] if a["agent"] == "audio")
    assert (audio["status"], audio["detail"]) == ("skipped", "no voice statement")
    assert next(a for a in run["agents"] if a["agent"] == "audio")["method"] == "No voice statement"


def test_the_audio_method_names_the_speech_model() -> None:
    evs = [{"evidence_id": "ev-audio-x", "attributes": {"method": "faster_whisper_medium"}}]
    assert demo.agent_method("audio", evs) == "Speech-to-text (faster-whisper medium) and value extraction"


def test_policies_have_a_client_display_number_and_label(client: TestClient) -> None:
    """The client sees "Tous risques · Contrat auto n° 1"; the POL-* reference stays the data."""
    from api import i18n

    policies = {p["policy_id"]: p for p in client.get("/api/policies").json()}
    assert {pid: p["number"] for pid, p in policies.items()} == i18n.POLICY_NUMBERS
    one = policies["POL-SYN-AUTO-001"]
    assert one["label"] == {
        "fr": "Tous risques · Contrat auto n° 1",
        "en": "Comprehensive · Car policy no. 1",
    }
    assert policies["POL-SYN-AUTO-004"]["label"]["fr"] == "Au tiers · Contrat auto n° 4"
    assert len({p["number"] for p in policies.values()}) == len(policies)  # one number per policy


def test_the_policy_picker_groups_by_formula(client: TestClient) -> None:
    """Groups from policies.json "product"; the coverage is said once per group, each contract adds
    only what differs (deductible, start date if not 1 January)."""
    policies = client.get("/api/policies").json()
    assert [p["number"] for p in policies] == [1, 2, 5, 6, 7, 3, 4]  # premium, standard, basic
    by_no = {p["number"]: p for p in policies}
    assert {p["formula"] for p in policies} == {"premium", "standard", "basic"}
    assert by_no[1]["formula_name"] == {"fr": "Tous risques", "en": "Comprehensive"}
    assert (
        by_no[3]["formula_name"]["fr"] == "Dommages collision"
        and by_no[4]["formula_name"]["fr"] == "Au tiers"
    )
    assert by_no[1]["coverage_text"]["fr"] == "Collision, vol, bris de glace"
    assert by_no[1]["terms"] == {"fr": "franchise 300 €", "en": "€300 deductible"}
    assert by_no[3]["terms"]["fr"] == "franchise 750 € · depuis le 1er juin 2026"
    assert by_no[4]["terms"] == {"fr": "sans franchise", "en": "no deductible"}
    assert by_no[1]["description"]["fr"] == "Collision, vol, bris de glace · franchise 300 €"  # unchanged


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_client_pages_name_the_policy_and_handlers_keep_the_reference(client: TestClient, lang: str) -> None:
    view = client.get(f"/api/claims/CLM-SYN-003/client-view?lang={lang}").json()
    assert view["policy_name"] == ("Contrat auto n° 3" if lang == "fr" else "Car policy no. 3")
    assert "POL-" not in json.dumps(view, ensure_ascii=False)
    handler = client.get("/api/claims/CLM-SYN-003/handler-view").json()["summary"]
    assert (handler["policy"], handler["policy_number"]) == ("POL-SYN-AUTO-003", 3)


def test_unknown_claim_and_degradation_are_refused(client: TestClient) -> None:
    assert client.post("/api/run", json={"claim_ref": "NOPE"}).status_code == 404
    bad = client.post("/api/run", json={"claim_ref": "CLM-SYN-001", "degrade": {"rm_rf": True}})
    assert bad.status_code == 422


def test_degraded_runs_never_write_to_data_or_results(client: TestClient) -> None:
    roots = [
        DATA_DIR / "sample-claim",
        DATA_DIR / "synthetic-dataset",
        DATA_DIR / "demo-photo-claims",
        RESULTS_DIR,
    ]
    before = [_tree(r) for r in roots]
    for degrade in ({"corrupt_estimate": True}, {"drop_attachment": True, "shift_date": True}):
        res = client.post("/api/run", json={"claim_ref": "CLM-SYN-001", "degrade": degrade})
        assert res.status_code == 200 and res.json()["degradations"]
        assert res.json()["decision"]["rule_fired"] in {"R1_blocking_error", "R3_outside_period"}
    assert [_tree(r) for r in roots] == before


# ---------------------------------------------------------------- client view never leaks


def test_client_view_of_a_fraud_review_claim_is_neutral(client: TestClient) -> None:
    assert (
        client.post("/api/run", json={"claim_ref": "CLM-SYN-003"}).json()["decision"]["route"]
        == "fraud_review"
    )
    view = client.get("/api/claims/CLM-SYN-003/client-view").json()
    _assert_client_safe(view)
    assert view["status"] == "additional_check"
    assert view["title"] == "Additional check by our team"
    assert view["documents_needed"] and view["payable_amount_eur"] is None


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_no_client_view_leaks_on_any_claim(client: TestClient, lang: str) -> None:
    for item in client.get("/api/claims").json():
        view = client.get(f"/api/claims/{item['claim_ref']}/client-view?lang={lang}").json()
        _assert_client_safe(view)
        assert view["lang"] == lang


def test_client_view_in_french(client: TestClient) -> None:
    check = client.get("/api/claims/CLM-SYN-003/client-view?lang=fr").json()
    assert check["title"] == "Vérification complémentaire par notre équipe"
    assert all(d and not d.startswith(("Your", "Photos of", "Any ")) for d in check["documents_needed"])
    covered = client.get("/api/claims/CLM-SYN-001/client-view?lang=fr").json()
    assert "1 550,00 EUR" in covered["message"]
    assert covered["policy_clauses"] == ["Dommages collision", "Franchise"]
    assert "« Dommages collision » et « Franchise »" in covered["letter"]
    assert covered["incident"]["date"] == "17 nov. 2026"
    not_covered = client.get("/api/claims/CLM-SYN-004/client-view?lang=fr").json()
    assert not_covered["message"] == "Votre contrat ne couvre pas une panne mécanique."
    assert client.get("/api/claims/CLM-SYN-001/client-view?lang=de").status_code == 422


def test_client_view_of_a_covered_claim_shows_the_payable_amount(client: TestClient) -> None:
    view = client.get("/api/claims/CLM-SYN-001/client-view").json()
    assert (view["status"], view["payable_amount_eur"]) == ("covered", 1550)
    assert "1 550.00 EUR" in view["message"] and "300.00 EUR" in view["message"]
    assert view["policy_clauses"] == ["Collision damage", "Deductible"]


def test_a_check_never_names_a_clause(client: TestClient) -> None:
    """A fraud or human review cites internal clauses (C-03, C-04): the client sees none of them."""
    for ref in ("CLM-SYN-002", "CLM-SYN-003"):
        view = client.get(f"/api/claims/{ref}/client-view").json()
        assert view["status"] == "additional_check" and view["policy_clauses"] == []


def test_claim_titles_describe_the_incident(client: TestClient) -> None:
    """One FR/EN title table derived from incident type and description (no outcome, no suspicion)."""
    titles = {c["claim_ref"]: c["title"] for c in client.get("/api/claims").json()}
    assert titles["CLM-SYN-001"] == {
        "fr": "Choc latéral lors d'un stationnement",
        "en": "Side impact while parking",
    }
    assert titles["CLM-SYN-002"] == {"fr": "Choc avant à faible vitesse", "en": "Low-speed front impact"}
    assert titles["CLM-SYN-003"] == {
        "fr": "Dégâts importants après un incident de nuit",
        "en": "Major damage after an overnight incident",
    }
    assert titles["CLM-SYN-004"] == {"fr": "Panne moteur", "en": "Engine failure"}
    banned = re.compile(r"présum|alleged|fraud|suspic|soup[cç]on|contradiction|covered|couvert|exclu", re.I)
    for title in titles.values():
        assert not any(banned.search(t) for t in title.values()), title


def test_not_covered_names_the_clause_title_not_its_code(client: TestClient) -> None:
    view = client.get("/api/claims/CLM-SYN-004/client-view").json()
    assert view["status"] == "not_covered" and view["policy_clauses"] == ["Mechanical failure"]
    _assert_client_safe(view)


def test_handler_view_has_the_not_proof_note(client: TestClient) -> None:
    view = client.get("/api/claims/CLM-SYN-003/handler-view").json()
    assert view["risk"]["note"].startswith("Risk indicators, not proof of fraud")
    assert len(view["risk"]["indicators"]) == 3 and view["decision"]["needs_human_decision"] is True
    assert {c["label"] for c in view["checks"]} >= {
        "Incident date within the policy period",
        "Incident type covered",
    }


@pytest.mark.parametrize("cid", [*SYN_IDS, "CLM-DEMO-001"])
def test_handler_explanation_is_plain_language(client: TestClient, cid: str) -> None:
    view = client.get(f"/api/claims/{cid}/handler-view").json()
    text = view["decision"]["explanation"]
    assert text and not re.search(r"\bC-\d{2}\b|\bev-|\bR\d_|score \d", text), text
    assert view["technical"]["citations"], "the exact citations stay in the technical details"


def test_demo_photo_is_blurred_or_explained(client: TestClient) -> None:
    res = client.get("/api/demo-photo")
    if PHO_001_PHOTO.is_file():
        assert res.status_code == 200 and res.content[:2] == b"\xff\xd8"
    else:
        assert res.status_code == 404 and "VehiDE" in res.json()["detail"]


# ---------------------------------------------------------------- handler actions and audit log


def test_actions_require_a_reason(client: TestClient) -> None:
    for body in (
        {"action": "approve"},
        {"action": "approve", "reason": "  "},
        {"action": "approve", "reason": ""},
    ):
        assert client.post("/api/claims/CLM-SYN-002/actions", json=body).status_code == 422
    no_decision = client.post(
        "/api/claims/CLM-SYN-002/actions", json={"action": "override", "reason": "checked"}
    )
    assert no_decision.status_code == 422


def test_actions_are_logged_and_never_change_the_pipeline_output(client: TestClient) -> None:
    before = client.post("/api/run", json={"claim_ref": "CLM-SYN-003"}).json()["decision"]
    body = {
        "action": "override",
        "new_decision": "covered",
        "reason": "Garage confirmed the quote date by phone.",
    }
    entry = client.post("/api/claims/CLM-SYN-003/actions", json=body).json()
    assert entry["who"] == "demo handler" and entry["reason"] == body["reason"]
    assert (entry["previous_decision"], entry["new_decision"]) == ("undetermined", "covered")
    assert date.fromisoformat(entry["when"][:10])
    log = (client.app.state.runtime.audit_file).read_text(encoding="utf-8").splitlines()
    assert json.loads(log[-1])["claim_id"] == "CLM-SYN-003"
    handler = client.get("/api/claims/CLM-SYN-003/handler-view").json()
    assert handler["audit_log"][-1]["reason"] == body["reason"]
    assert handler["current"] == {"decision": "covered", "route": "human_decision", "by": "handler"}
    assert handler["decision"]["needs_human_decision"] is False
    view = client.get("/api/claims/CLM-SYN-003/client-view").json()
    _assert_client_safe(view)
    assert view["reviewed_by_a_person"] is True and view["status"] == "covered"
    assert client.post("/api/run", json={"claim_ref": "CLM-SYN-003"}).json()["decision"] == before


# ---------------------------------------------------------------- uploads


def _jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (120, 130, 140)).save(buf, format="JPEG")
    return buf.getvalue()


FORM = {
    "policy_id": "POL-SYN-AUTO-001",
    "incident_date": "2026-11-20",
    "incident_type": "collision",
    "description": "Rear bumper hit while parking (demo data).",
    "declared_amount": "900",
}
QUOTE = (
    "quote.txt",
    b"DEVIS\nZone: pare-chocs arriere\nMontant total TTC: 900 EUR\nDate du devis: 2026-11-21\n",
)


def test_a_valid_submission_runs_the_pipeline(client: TestClient) -> None:
    files = [("photos", ("my photo.jpg", _jpeg(), "image/jpeg")), ("estimate", (*QUOTE, "text/plain"))]
    res = client.post("/api/submit", data=FORM, files=files)
    assert res.status_code == 200, res.text
    sub = res.json()["submission_id"]
    folder = client.app.state.runtime.claims_dir / sub
    assert sorted(p.name for p in (folder / "attachments").iterdir()) == ["photo-1.jpg", "repair-quote.txt"]
    assert sub in {c["claim_ref"] for c in client.get("/api/claims").json()}
    _assert_client_safe(client.get(f"/api/claims/{sub}/client-view").json())
    photo = client.get(f"/api/attachments/{sub}/photo-1.jpg")
    assert photo.status_code == 200 and photo.headers["content-type"] == "image/jpeg"


@pytest.mark.parametrize(
    ("files", "status", "message"),
    [
        ([("photos", (f"p{i}.jpg", _jpeg(), "image/jpeg")) for i in range(7)], 413, "up to 6 files"),
        ([("photos", ("big.jpg", b"\xff\xd8\xff" + b"0" * (10 * 1024 * 1024), "image/jpeg"))], 413, "10 MB"),
        ([("photos", ("anim.gif", b"GIF89a....", "image/gif"))], 415, "JPG or PNG"),
        ([("photos", ("fake.jpg", b"#!/bin/sh\necho hi", "image/jpeg"))], 415, "JPG or PNG"),
        ([("estimate", ("quote.pdf", b"not a pdf", "application/pdf"))], 415, "not a valid PDF"),
        ([("estimate", ("quote.exe", b"MZ", "application/octet-stream"))], 415, "PDF or a text file"),
        ([("estimate", QUOTE), ("estimate", QUOTE)], 422, "one repair quote"),
    ],
)
def test_upload_limits_and_types(client: TestClient, files: list, status: int, message: str) -> None:
    res = client.post("/api/submit", data=FORM, files=files)
    assert res.status_code == status and message in res.json()["detail"]


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("incident_date", "2026-02-30", "valid date"),
        ("incident_date", "2999-01-01", "future"),
        ("incident_type", "alien_attack", "what happened"),
        ("declared_amount", "0", "between 1 and"),
        ("declared_amount", "inf", "between 1 and"),
        ("description", " ", "Describe what happened"),
    ],
)
def test_form_validation(client: TestClient, field: str, value: str, message: str) -> None:
    res = client.post("/api/submit", data={**FORM, field: value}, files=[("estimate", QUOTE)])
    assert res.status_code == 422 and message in res.text


@pytest.mark.parametrize(
    ("policy_id", "kept"), [("unknown", ""), ("POL-NOT-REAL", "POL-NOT-REAL"), ("<b>", "")]
)
def test_an_unknown_policy_goes_to_a_claims_handler(client: TestClient, policy_id: str, kept: str) -> None:
    """The "I don't know my number / other policy" option, or a number that is not in the list: the claim is
    filed without a policy, never decided automatically, and the client reads one plain sentence."""
    res = client.post("/api/submit", data={**FORM, "policy_id": policy_id}, files=[("estimate", QUOTE)])
    assert res.status_code == 200, res.text
    ref = res.json()["claim_ref"]
    folder = client.app.state.runtime.claims_dir / ref
    assert json.loads((folder / "claims.json").read_text("utf-8"))[0]["policy_id"] == kept
    assert json.loads((folder / "policies.json").read_text("utf-8")) == []
    d = client.app.state.runtime.run(ref)["decision"]
    assert d["route"] == "human_review" and d["decision"] == "undetermined"
    for lang, sentence in (
        ("fr", "Nous n'avons pas pu retrouver votre contrat : un gestionnaire va vérifier votre dossier"),
        ("en", "We could not find your policy: a claims handler will check your claim"),
    ):
        view = client.get(f"/api/claims/{ref}/client-view?lang={lang}").json()
        assert view["status"] == "additional_check" and view["message"].startswith(sentence)
        assert view["payable_amount_eur"] is None and view["policy_description"] is None
        _assert_client_safe(view)


# ---------------------------------------------------------------- attachments, blind proof, metrics


@pytest.mark.parametrize(
    "path",
    [
        "/api/attachments/CLM-SYN-001/..%2F..%2Fpyproject.toml",
        "/api/attachments/CLM-SYN-001/claims.json",
        "/api/attachments/CLM-SYN-001/..",
        "/api/attachments/NOPE/repair-estimate.txt",
        "/api/attachments/CLM-SYN-001/%2E%2E%5Cpyproject.toml",
    ],
)
def test_attachment_traversal_is_refused(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 404


def test_attachment_text_is_served_with_a_strict_policy(client: TestClient) -> None:
    res = client.get("/api/attachments/CLM-SYN-001/repair-estimate.txt")
    assert res.status_code == 200 and "Montant total TTC" in res.text
    assert "default-src 'none'" in res.headers["content-security-policy"]


@pytest.mark.skipif(not PHO_001_PHOTO.is_file(), reason="needs the VehiDE download")
def test_vehide_photos_are_always_blurred(client: TestClient) -> None:
    res = client.get(f"/api/attachments/PHO-001/{PHO_001_PHOTO.name}")
    assert res.status_code == 200 and res.headers["content-type"] == "image/jpeg"
    assert res.content != PHO_001_PHOTO.read_bytes()


def test_blind_proof_is_identical(client: TestClient) -> None:
    proof = client.post("/api/blind-proof", json={"claim_ref": "CLM-SYN-003"}).json()
    assert proof["identical"] is True and proof["folder_contents"] == ["evidence-store.json"]


def test_metrics_and_policies(client: TestClient) -> None:
    m = client.get("/api/metrics").json()
    assert m["metrics"]["decisions"]["hidden_v2"]["all_fields_match"] == 1.0
    assert "cases" not in m["metrics"]["perturbations"]
    assert {p["policy_id"] for p in client.get("/api/policies").json()} >= {"POL-SYN-AUTO-001"}


def test_cors_only_for_the_local_dev_server(client: TestClient) -> None:
    ok = client.options(
        "/api/claims", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"}
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    other = client.get("/api/claims", headers={"Origin": "https://example.com"})
    assert "access-control-allow-origin" not in other.headers


def test_front_end_placeholder_when_not_built(client: TestClient) -> None:
    assert "not built" in client.get("/").text


def test_contracts_are_described_in_plain_words(client: TestClient) -> None:
    by_id = {p["policy_id"]: p["description"] for p in client.get("/api/policies").json()}
    assert by_id["POL-SYN-AUTO-001"] == {
        "fr": "Collision, vol, bris de glace · franchise 300 €",
        "en": "Collision, theft, glass breakage · €300 deductible",
    }
    assert by_id["POL-SYN-AUTO-003"]["fr"] == "Collision · franchise 750 € · depuis le 1er juin 2026"
    assert by_id["POL-SYN-AUTO-003"]["en"] == "Collision · €750 deductible · from 1 June 2026"
    assert by_id["POL-SYN-AUTO-004"] == {
        "fr": "Responsabilité civile uniquement · sans franchise",
        "en": "Third-party liability only · no deductible",
    }
    for text in (d for pair in by_id.values() for d in pair.values()):
        assert "auto-" not in text and "_" not in text  # no product code, no coverage key
    view = client.get("/api/claims/CLM-SYN-001/client-view?lang=fr").json()
    assert view["policy_description"] == "Collision, vol, bris de glace · franchise 300 €"
