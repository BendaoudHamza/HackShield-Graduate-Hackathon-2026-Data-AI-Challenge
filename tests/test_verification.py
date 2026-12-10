"""Cross-document engine on synthetic extractions (no model needed)."""
import pytest

from vericlaim.extractors import Extraction, iso_date, norm_plate, num
from vericlaim.verification import ClaimBundle, Engine

POLICY = {"policy_id": "POL-T", "effective_from": "2026-01-01", "effective_to": "2026-12-31",
          "coverage": ["collision_damage"], "deductible_eur": 300}


def constat(**kw):
    c = Extraction("constat", "constat.jpg", "nuextract3")
    c.detected_type = "constat_amiable"
    base = {"numbering": "MA23", "date_accident": "2026-08-02", "lieu": "Rabat", "immatriculation_A": "12345-A-6",
            "assureur_A": "Assureur X", "numero_police_A": "POL-T", "conducteur_nom_A": "Fictif",
            "point_de_choc_A": "pare-choc avant", "cases_A": [1], "cases_B": [2], "nb_cases_A": 1,
            "signature_A": "presente", "signature_B": "presente", "marque_A": "Toyota"}
    base.update(kw)
    for k, v in base.items():
        c.set(k, v, 0.75)
    return c


def devis(lines, **kw):
    x = Extraction("devis", "devis.jpg", "nuextract3")
    x.detected_type = "devis"
    base = {"date_devis": "2026-08-05", "vehicule_immatriculation": "12345-A-6", "total_ht": sum(l[1] for l in lines),
            "tva": 0, "total_ttc": sum(l[1] for l in lines), "devise": "EUR"}
    base.update(kw)
    for k, v in base.items():
        x.set(k, v, 0.75)
    x.line_items = [{"n": i + 1, "designation": d, "quantite": 1, "prix_unitaire": m, "montant": m, "page": 1,
                     "confidence": 0.75} for i, (d, m) in enumerate(lines)]
    return x


def run(c=None, x=None, photos=None, **decl):
    d = {"incident_date": "2026-08-02", "incident_type": "collision", "claimed_amount": 1000, "third_party": True,
         "currency": "EUR", "insured_vehicle": "A"}
    d.update(decl)
    return Engine().run(ClaimBundle("T", d, c, x, policy=POLICY, photos=photos if photos is not None else [
        {"file": "p.jpg", "detections": [{"part": "front_bumper", "confidence": 0.8, "damage_label": "bosse",
                                          "agreement": True}]}]))


def rules(r):
    return {f["rule"] for f in r["findings"]}


def test_consistent_claim_is_verified():
    r = run(constat(), devis([("Pare-choc avant", 800), ("Main d'oeuvre", 200)]))
    assert r["status"] == "VERIFIED" and r["score"] >= 80, r["findings"]


def test_front_declared_rear_estimated_is_critical():
    r = run(constat(), devis([("Remplacement pare-chocs arriere", 1000)]))
    f = [f for f in r["findings"] if f["rule"] == "DEV-04"][0]
    assert f["severity"] == "critical" and r["status"] == "HIGH_RISK"
    assert "pare-chocs avant" in " ".join(f["explanation"]) and "arriere" in " ".join(f["explanation"])
    assert all("fraude" not in a.lower() or "pas une preuve" in a.lower() for a in f["explanation"])


@pytest.mark.parametrize("declared,line,rule", [
    ("porte avant gauche", "Remplacement porte arriere droite", "DEV-05"),
    ("phare avant", "Remplacement feu arriere", "DEV-04"),
    ("aile avant", "Reparation moteur", "DEV-06"),
])
def test_part_conflicts(declared, line, rule):
    assert rule in rules(run(constat(point_de_choc_A=declared), devis([(line, 900)])))


def test_secondary_part_is_minor_not_fraud():
    r = run(constat(), devis([("Pare-choc avant", 800), ("Radiateur", 200)]))
    f = [f for f in r["findings"] if f["rule"] == "DEV-07"][0]
    assert f["severity"] == "minor"


@pytest.mark.parametrize("est,acc,rule,sev", [
    ("2026-07-20", "2026-08-02", "DAT-05", "critical"),   # estimate before accident
    (None, "2026-08-02", "DAT-04", "major"),             # estimate date missing
    ("2026-08-05", None, "DAT-01", "major"),             # accident date missing in constat
    ("2099-01-01", "2026-08-02", "DAT-03", "critical"),  # impossible date
])
def test_date_rules(est, acc, rule, sev):
    r = run(constat(date_accident=acc), devis([("Pare-choc avant", 800)], date_devis=est))
    assert any(f["rule"] == rule and f["severity"] == sev for f in r["findings"])


def test_estimate_after_accident_ok():
    assert not {"DAT-05", "DAT-04"} & rules(run(constat(), devis([("Pare-choc avant", 800)])))


def test_human_quotation_date_before_accident():
    assert "DAT-07" in rules(run(constat(), devis([("Pare-choc avant", 800)]), quotation_date="2026-08-01"))


def test_missing_constat_incomplete_never_assumed():
    r = run(None, devis([("Pare-choc avant", 800)]), damaged_area="pare-choc avant")
    assert r["status"] == "INCOMPLETE" and "constat" in r["missing"] and r["category_scores"]["constat"] == 0


def test_not_a_constat():
    c = constat()
    c.detected_type = "autre_document"
    c.fields["_ocr_form_check"] = {"value": {"is_constat": False, "keyword_hits": 0}}
    assert "CON-01" in rules(run(c, devis([("Pare-choc avant", 800)])))


def test_missing_signature_and_fields():
    r = run(constat(signature_B="absente", lieu=None, assureur_A=None, numero_police_A=None),
            devis([("Pare-choc avant", 800)]))
    assert {"CON-05", "CON-04"} <= rules(r)


def test_plate_mismatch():
    r = run(constat(), devis([("Pare-choc avant", 800)], vehicule_immatriculation="99999-B-1"))
    assert "IDN-01" in rules(r)


def test_math_errors():
    x = devis([("Pare-choc avant", 800), ("Capot", 400)], total_ht=1500, tva=300, total_ttc=1700)
    x.line_items[1]["quantite"] = 2  # 2 x 400 != 400
    assert {"FIN-01", "FIN-02", "FIN-03"} <= rules(run(constat(), x))


@pytest.mark.parametrize("requested,policy_ded,state", [
    (1000, 300, "required_missing"),
    (700, 300, "correctly_declared"),
    (None, 0, "not_applicable"),
    (None, 300, "unverifiable"),
])
def test_franchise_states(requested, policy_ded, state):
    POLICY["deductible_eur"] = policy_ded
    try:
        r = run(constat(), devis([("Pare-choc avant", 1000)]), requested_reimbursement=requested)
    finally:
        POLICY["deductible_eur"] = 300
    assert r["franchise"]["state"] == state
    assert ("FIN-06" in rules(r)) == (state == "required_missing")


def test_no_deductible_no_penalty():
    POLICY["deductible_eur"] = 0
    try:
        r = run(constat(), devis([("Pare-choc avant", 1000)]), requested_reimbursement=1000)
    finally:
        POLICY["deductible_eur"] = 300
    assert r["category_scores"]["financial"] == 100


def test_photos_contradict_estimate():
    photos = [{"file": "p.jpg", "detections": [{"part": "front_bumper", "confidence": 0.9, "damage_label": "bosse"}]}]
    r = run(constat(point_de_choc_A="pare-chocs arriere"), devis([("pare-chocs arriere", 900)]), photos=photos)
    assert {"VIS-02", "VIS-03"} <= rules(r)


def test_low_confidence_photo_not_claimed_as_damage():
    photos = [{"file": "p.jpg", "detections": [{"part": "front_bumper", "confidence": 0.1, "damage_label": "bosse"}]}]
    assert "VIS-01" in rules(run(constat(), devis([("Pare-choc avant", 800)]), photos=photos))


def test_bareme_in_report():
    r = run(constat(cases_A=[8], cases_B=[11]), devis([("Pare-choc avant", 800)]))
    assert r["bareme"]["cid_case"] == 12 and r["bareme"]["share_A"] == 0


def test_printed_box_total_not_flagged():
    assert "CON-06" not in rules(run(constat(nb_cases_A=23, cases_A=[17]), devis([("Pare-choc avant", 800)])))
    assert "CON-06" in rules(run(constat(nb_cases_A=3, cases_A=[1]), devis([("Pare-choc avant", 800)])))


def test_normalizers():
    assert norm_plate("12345 - أ - 6") == "12345A6"
    assert iso_date("21/04/2021") == "2021-04-21" and iso_date("2021-13-40") is None
    assert num("7 100,00") == 7100.0 and num("1,200.50") == 1200.5


def test_config_weights_sum_and_status_thresholds():
    from vericlaim.verification import load_config
    cfg = load_config()
    assert sum(cfg["weights"].values()) == 100


def test_single_model_low_confidence_ignored():
    photos = [{"file": "p.jpg", "detections": [{"part": "back_bumper", "confidence": 0.42, "damage_label": "rayure",
                                                "agreement": False}]}]
    r = run(constat(), devis([("Pare-choc avant", 800)]), photos=photos)
    assert "VIS-02" not in rules(r) and "VIS-01" in rules(r)


def test_franchise_currency_mismatch_not_computed():
    r = run(constat(), devis([("Pare-choc avant", 1000)], devise="MAD"), currency="MAD")
    assert r["franchise"]["state"] == "unverifiable" and "conversion" in r["franchise"]["explanation"]
    assert r["franchise"].get("expected_reimbursement") is None


def test_unreadable_constat_is_not_called_fake():
    c = constat()
    c.backend, c.detected_type = "ocr-regex", "illisible"
    c.fields["_ocr_form_check"] = {"value": {"is_constat": False, "keyword_hits": 0, "ocr_text_chars": 0}}
    r = rules(run(c, devis([("Pare-choc avant", 800)])))
    assert "CON-02" in r and "CON-01" not in r


def test_rear_bumper_not_neighbour_of_side_door():
    from vericlaim.parts import compatible, parse_part
    assert compatible(parse_part("pare-chocs arriere"), parse_part("porte avant gauche")) == "unknown"
    assert compatible(parse_part("aile avant gauche"), parse_part("porte avant gauche")) == "adjacent"
