"""Step 4 - consistency checks. Reads ONLY the EvidenceStore.

Four kinds of findings:
  missing        - required evidence absent (C-03: not a fraud signal)
  quality        - unreadable / low-quality / uncertain evidence
  policy         - incident outside period or type not covered
  contradiction  - facts that disagree across sources (C-04)
Each finding cites the evidence ids it is based on.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from .config import AMOUNT_TOLERANCE
from .evidence_store import EvidenceStore

# Which guarantee of the policy must be present for each incident type. Vandalism is paid
# under collision_damage in the synthetic contract; mechanical failure maps to None because
# clause C-02 excludes it whatever the guarantees.
COVERAGE_FOR_TYPE = {"collision": "collision_damage", "theft": "theft", "glass": "glass",
                     "vandalism": "collision_damage", "mechanical_failure": None}
# Words that describe circumstances nobody can check. Weak signal only (weight 0.05 in fraud.py):
# plenty of honest claims happen at night on an empty street.
NARRATIVE_CUES = ("alleged", "overnight", "pretendu", "pendant la nuit", "unattended", "sans temoin")
SEV = ["none", "minor", "moderate", "severe"]


def _f(kind, code, severity, message, ids):
    return {"kind": kind, "code": code, "severity": severity, "message": message, "evidence_ids": ids}


def _attr(store, eid, key):
    e = store.get(eid)
    return e.attributes.get(key) if e else None


def _first(store, prefix):
    return next((e for e in store._ev.values() if e.evidence_id.startswith(prefix)), None)


def run_checks(store: EvidenceStore) -> list[dict[str, Any]]:
    F: list[dict[str, Any]] = []
    ev = list(store._ev.values())

    # -- missing
    for e in ev:
        if e.evidence_id.startswith("ev-ingest-missing"):
            F.append(_f("missing", f"missing_{e.attributes['missing']}", "high", e.claim, [e.evidence_id]))

    # -- reused photos (same picture already filed in another dossier)
    for e in ev:
        if e.evidence_id.startswith("ev-image-reused-"):
            F.append(_f("contradiction", "photo_reused", "high", e.claim, [e.evidence_id]))

    # -- routing: VeriClaim only decides AUTO claims (zero-shot domain routing)
    dom = store.get("ev-form-claim-domain")
    if dom and dom.attributes.get("claim_domain", "auto") != "auto":
        F.append(_f("quality", "out_of_domain", "high",
                    f"Le dossier ressemble a un sinistre '{dom.attributes['claim_domain']}', hors perimetre auto : "
                    "routage vers un gestionnaire.", [dom.evidence_id]))

    # -- quality
    for e in ev:
        if e.evidence_id.startswith("ev-pdf-unreadable"):
            F.append(_f("quality", "extraction_failed", "high", e.claim, [e.evidence_id]))
        elif e.evidence_id.endswith(("-low-quality", "-unusable")):
            F.append(_f("quality", "low_quality", "medium", e.claim, [e.evidence_id]))
        elif e.evidence_id.endswith("-view-mismatch"):
            F.append(_f("quality", "view_mismatch", "medium", e.claim, [e.evidence_id]))
        elif e.evidence_id.startswith("ev-pdf-classification"):
            st = e.attributes.get("status")
            if st == "rejected":
                F.append(_f("quality", "document_rejected", "high", e.claim, [e.evidence_id]))
            elif st == "manual_review":
                F.append(_f("quality", "document_uncertain", "medium", e.claim, [e.evidence_id]))

    # -- policy
    inc_date = _attr(store, "ev-form-incident-date", "incident_date")
    itype = _attr(store, "ev-form-incident-type", "incident_type")
    if store.get("ev-policy-not-found"):
        F.append(_f("policy", "policy_not_found", "high", "Police introuvable.", ["ev-policy-not-found"]))
    else:
        frm, to = _attr(store, "ev-policy-period", "effective_from"), _attr(store, "ev-policy-period", "effective_to")
        if inc_date and frm and not (frm <= inc_date <= to):
            F.append(_f("policy", "outside_policy_period", "high",
                        f"Le sinistre du {inc_date} est hors de la periode de validite ({frm} - {to}).",
                        ["ev-form-incident-date", "ev-policy-period"]))
        cov = _attr(store, "ev-policy-coverage", "coverage") or []
        needed = COVERAGE_FOR_TYPE.get(itype, "unknown")
        if needed is None or (needed != "unknown" and needed not in cov):
            F.append(_f("policy", "type_not_covered", "high",
                        f"Le type '{itype}' n'est pas couvert par les garanties ({', '.join(cov)}).",
                        ["ev-form-incident-type", "ev-policy-coverage"]))

    # -- contradictions
    declared = _attr(store, "ev-form-declared-amount", "amount_eur")
    est = _first(store, "ev-pdf-estimate-amount")
    if declared and est:
        # Symmetric ratio: a quote 2x the declared amount and a declared amount 2x the quote are
        # equally suspicious. Within AMOUNT_TOLERANCE it is rounding / VAT, not a contradiction.
        ratio = max(declared, est.attributes["amount_eur"]) / max(min(declared, est.attributes["amount_eur"]), 1)
        if ratio > 1 + AMOUNT_TOLERANCE:
            sev = "high" if ratio >= 1.5 else "medium"
            F.append(_f("contradiction", "amount_mismatch", sev,
                        f"Montant declare {declared:g} EUR vs devis {est.attributes['amount_eur']:g} EUR (x{ratio:.1f}).",
                        ["ev-form-declared-amount", est.evidence_id]))
    est_date = _first(store, "ev-pdf-estimate-date")
    if inc_date and est_date:
        d_est, d_inc = est_date.attributes["estimate_date"], inc_date
        if d_est < d_inc:
            F.append(_f("contradiction", "estimate_before_incident", "high",
                        f"Le devis ({d_est}) est anterieur au sinistre declare ({d_inc}).",
                        ["ev-form-incident-date", est_date.evidence_id]))
        # A quote months after the accident is unusual but explainable (waiting for a garage).
        elif (date.fromisoformat(d_est) - date.fromisoformat(d_inc)).days > 90:
            F.append(_f("contradiction", "estimate_late", "low",
                        f"Devis etabli plus de 90 jours apres le sinistre ({d_est}).",
                        ["ev-form-incident-date", est_date.evidence_id]))

    dmg = [e for e in store.by_type("image") if "-damage-" in e.evidence_id]
    img_views = [e for e in store.by_type("image") if "-damage-" in e.evidence_id or e.evidence_id.endswith("-no-damage")]
    max_sev = max((e.attributes.get("severity", "none") for e in dmg), key=SEV.index, default="none")
    desc = store.get("ev-form-description")
    # "violent choc / totally destroyed" in the text but at most moderate damage on the photos:
    # classic exaggeration pattern. Only checked when we actually have usable photos.
    if desc and desc.attributes.get("intensity_words") and img_views and SEV.index(max_sev) < SEV.index("severe"):
        F.append(_f("contradiction", "severity_mismatch", "medium",
                    f"Description '{', '.join(desc.attributes['intensity_words'])}' alors que les photos montrent "
                    f"au plus une gravite '{max_sev}'.", ["ev-form-description"] + [e.evidence_id for e in img_views][:4]))
    if desc and any(c in desc.attributes["description"].lower() for c in NARRATIVE_CUES):
        F.append(_f("contradiction", "narrative_cue", "low",
                    "Circonstances non verifiables (incident allegue / nocturne / sans temoin).", ["ev-form-description"]))

    # Zones are compared as "sides" (front / rear / left / right) and not as exact parts: the
    # customer writes "pare-choc", the garage "bouclier AV", the detector "front_bumper". Comparing
    # sides avoids false contradictions caused only by vocabulary.
    def sides_of(e):
        from .agents import declared_sides
        return set(declared_sides(f"{e.attributes.get('zone', '')} {e.attributes.get('view', '')}"))

    dmg_sides = set().union(*[sides_of(e) for e in dmg]) if dmg else set()
    if desc and img_views and desc.attributes.get("declared_sides"):
        decl = set(desc.attributes["declared_sides"])
        if not dmg:
            F.append(_f("contradiction", "declared_damage_not_visible", "medium",
                        "Aucun dommage detecte sur les photos fournies alors qu'un choc est declare.",
                        ["ev-form-description"] + [e.evidence_id for e in img_views][:4]))
        elif not (decl & dmg_sides):
            F.append(_f("contradiction", "zone_mismatch_declaration", "medium",
                        f"Zone declaree ({', '.join(sorted(decl))}) differente des zones endommagees vues "
                        f"({', '.join(sorted(dmg_sides))}).", ["ev-form-description"] + [e.evidence_id for e in dmg][:4]))
    zone = _first(store, "ev-pdf-estimate-zone")
    if zone and dmg and zone.attributes.get("zone_sides"):
        if not set(zone.attributes["zone_sides"]) & dmg_sides:
            F.append(_f("contradiction", "zone_mismatch_estimate", "medium",
                        f"Le devis vise '{zone.attributes['zone']}' mais les photos montrent des dommages ailleurs.",
                        [zone.evidence_id] + [e.evidence_id for e in dmg][:4]))
    hz = store.get("ev-form-damaged-area")
    if hz and dmg:
        from .agents import declared_sides
        hs = set(declared_sides(hz.attributes["damaged_area"]))
        if hs and not hs & dmg_sides:
            F.append(_f("contradiction", "zone_mismatch_human_entry", "medium",
                        f"Zone saisie '{hz.attributes['damaged_area']}' non retrouvee sur les photos.",
                        [hz.evidence_id] + [e.evidence_id for e in dmg][:4]))
    # -- audio declaration vs form / photos / estimate
    for au in [e for e in store.by_type("audio") if (e.attributes or {}).get("transcript")]:
        said = set(au.attributes.get("dates_mentioned") or [])
        if inc_date and said and inc_date not in said:
            F.append(_f("contradiction", "audio_date_mismatch", "medium",
                        f"Date dite dans la declaration orale ({', '.join(sorted(said))}) differente de la date "
                        f"declaree ({inc_date}).", [au.evidence_id, "ev-form-incident-date"]))
        # Only front vs rear is compared for audio: left/right is often swapped orally
        # ("my side" vs "the driver side") and would create noise.
        a_long = set(au.attributes.get("sides_mentioned") or []) & {"front", "rear"}
        ref_long, refs = set(), []
        if desc:
            ref_long |= set(desc.attributes.get("declared_sides") or []) & {"front", "rear"}
            refs.append(desc.evidence_id)
        if dmg:
            ref_long |= dmg_sides & {"front", "rear"}
            refs += [e.evidence_id for e in dmg][:2]
        if a_long and ref_long and not a_long & ref_long:
            F.append(_f("contradiction", "audio_zone_mismatch", "medium",
                        f"La declaration orale parle de l'{'/'.join('avant' if s == 'front' else 'arriere' for s in sorted(a_long))} "
                        f"alors que le formulaire / les photos indiquent l'{'/'.join('avant' if s == 'front' else 'arriere' for s in sorted(ref_long))}.",
                        [au.evidence_id] + refs))
    if store.get("ev-image-vehicle-mismatch"):
        F.append(_f("contradiction", "vehicle_mismatch", "high", store.get("ev-image-vehicle-mismatch").claim,
                    ["ev-image-vehicle-mismatch"]))
    return F


def summarize(findings: list[dict[str, Any]]) -> dict[str, Any]:
    contra = [f for f in findings if f["kind"] == "contradiction"]
    # One strong contradiction, or two independent medium ones, means the sources cannot all be
    # true at the same time -> "inconsistent" (sent to fraud review by the arbiter, rule R4).
    if any(f["severity"] == "high" for f in contra) or sum(f["severity"] == "medium" for f in contra) >= 2:
        status = "inconsistent"
    elif contra or any(f["kind"] in ("missing", "quality") for f in findings):
        status = "ambiguous"
    else:
        status = "consistent"
    return {"status": status, "issues": [f"[{f['kind']}/{f['code']}] {f['message']}" for f in findings]}
