"""Explainable fraud scoring and cross-modal consistency auditor."""

from __future__ import annotations

from datetime import date

from .parts import tokens
from .schemas import ScoreItem, ConsistencyReport, EvidenceItem, FraudAssessment


def _parse_iso(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return date.fromisoformat(val[:10])
    except ValueError:
        return None


def analyze_fraud_and_consistency(
    evidences: list[EvidenceItem],
    clauses: dict[str, dict[str, str]],
    has_estimate_document: bool,
    missing_files: list[str],
) -> tuple[FraudAssessment, ConsistencyReport, list[EvidenceItem]]:
    """Cross-check extracted evidences and produce explainable fraud signals + consistency status."""
    signals: list[str] = []
    issues: list[str] = []
    extra_evidences: list[EvidenceItem] = []
    card: list[ScoreItem] = []

    def flag(key, points, reason, sources):
        source_ids = [item.evidence_id for item in sources]
        evidence_id = f"ev-fraud-{key}"
        card.append(ScoreItem(evidence_id=evidence_id, points=points, sources=source_ids, reason=reason))
        extra_evidences.append(EvidenceItem(evidence_id=evidence_id, source_type="audit",
                               source_ref="consistency-auditor", claim=reason, confidence=1.0,
                               attributes={"points": points, "sources": source_ids}))
        signals.append(reason)
        issues.append(reason)

    form_date_ev = next((e for e in evidences if e.evidence_id == "ev-form-incident-date"), None)
    pdf_date_ev = next((e for e in evidences if e.evidence_id == "ev-pdf-estimate-date"), None)
    form_amount_ev = next((e for e in evidences if e.evidence_id == "ev-form-estimated-amount"), None)
    pdf_amount_ev = next((e for e in evidences if e.evidence_id == "ev-pdf-estimate-amount"), None)
    incident_ev = next((e for e in evidences if e.evidence_id == "ev-form-incident-description"), None)
    policy_ev = next((e for e in evidences if e.evidence_id == "ev-policy-summary"), None)

    incident_type = (incident_ev.attributes.get("incident_type", "collision") if incident_ev else "collision").lower()

    # 1. Missing required evidence (for collision claims) -> ambiguous, NOT fraud proof (Clause C-03)
    if missing_files:
        issues.append(f"Piece(s) jointe(s) introuvable(s) : {', '.join(missing_files)}.")
    if incident_type == "collision" and not has_estimate_document:
        issues.append("Devis de reparation manquant pour un sinistre collision (revue humaine requise).")

    # 2. Temporal contradiction: repair estimate dated BEFORE declared incident date
    inc_date = _parse_iso(form_date_ev.attributes.get("incident_date") if form_date_ev else None)
    est_date = _parse_iso(pdf_date_ev.attributes.get("estimate_date") if pdf_date_ev else None)
    if inc_date and est_date and est_date < inc_date and incident_type != "mechanical_failure":
        delta_days = (inc_date - est_date).days
        msg = (
            f"Contradiction temporelle : le devis ({est_date.isoformat()}) est anterieur de {delta_days} jour(s) "
            f"a la date d'incident declaree ({inc_date.isoformat()})."
        )
        flag("timeline", 45, msg, [form_date_ev, pdf_date_ev])

    # 3. Amount contradiction: declared amount vs repair estimate amount
    declared_amt = form_amount_ev.attributes.get("declared_amount_eur") if form_amount_ev else None
    estimate_amt = pdf_amount_ev.attributes.get("amount_eur") if pdf_amount_ev else None
    if declared_amt is not None and estimate_amt is not None and estimate_amt > 0:
        ratio = abs(float(declared_amt) - float(estimate_amt)) / float(estimate_amt)
        if ratio >= 0.30 and incident_type != "mechanical_failure":
            msg = (
                f"Ecart majeur de montant : {declared_amt:g} EUR declares contre "
                f"{estimate_amt:g} EUR sur le devis (ecart de {ratio * 100:.0f} %)."
            )
            flag("amount", 35, msg, [form_amount_ev, pdf_amount_ev])

    all_images = [e for e in evidences if e.source_type == "image"]
    photos = [e for e in all_images if e.attributes.get("severity") in {"minor", "moderate", "severe"}]
    if incident_type == "collision" and all_images and not photos and estimate_amt is not None and estimate_amt > 0:
        if all(e.attributes.get("severity") == "none" for e in all_images):
            issues.append(
                "Aucune photo ne montre de dommage alors qu'un devis de reparation est fourni (verification humaine requise)."
            )
    if incident_type == "collision" and photos:
        visual_parts = set().union(*(tokens(e.attributes.get("zone", "")) for e in photos))
        declarations = [e for e in evidences if e.evidence_id in {"ev-form-incident-description", "ev-pdf-estimate-zone"}]
        mismatches = []
        for item in declarations:
            parts = tokens(item.attributes.get("zone") or item.attributes.get("description", ""))
            if parts and visual_parts and parts.isdisjoint(visual_parts):
                mismatches.append(item)
        if mismatches:
            flag("parts-" + mismatches[0].source_type, 30, "Pieces declarees et dommages visibles discordants.",
                 [*mismatches, *photos])
        # Broad synthetic EUR bands. Use the lowest floor and sum of ceilings across photos.
        bands = {"minor": (0, 1200), "moderate": (150, 5000), "severe": (1800, 30000)}
        ranges = [bands[e.attributes["severity"]] for e in photos]
        if estimate_amt is not None and not min(low for low, _ in ranges) <= estimate_amt <= sum(high for _, high in ranges):
            flag("severity-cost", 40, "Montant du devis hors fourchette indicative des dommages visibles.",
                 [pdf_amount_ev, *photos])

    # 3b. Cross-modal audio statement checks (type & damaged zone consistency)
    audios = [e for e in evidences if e.source_type == "audio"]
    for audio_ev in audios:
        reported_type = audio_ev.attributes.get("reported_incident_type")
        if reported_type and incident_ev and reported_type.lower() != incident_type:
            flag(
                "audio-type",
                40,
                f"Contradiction audio/formulaire : la declaration audio evoque '{reported_type}' "
                f"contre '{incident_type}' dans le formulaire.",
                [audio_ev, incident_ev],
            )
        if incident_type == "collision" and photos:
            visual_parts = set().union(*(tokens(e.attributes.get("zone", "")) for e in photos))
            audio_parts = tokens(audio_ev.attributes.get("reported_zone") or audio_ev.attributes.get("transcript", ""))
            if audio_parts and visual_parts and audio_parts.isdisjoint(visual_parts):
                flag(
                    "audio-parts",
                    30,
                    "Zone decrite dans la declaration audio et dommages visibles discordants.",
                    [audio_ev, *photos],
                )

    # 4. Policy effective date check
    if policy_ev and not policy_ev.attributes.get("within_effective_dates", True):
        msg = "La date du sinistre declaree est hors periode de validite de la police."
        issues.append(msg)

    if incident_type not in {"collision", "mechanical_failure"}:
        issues.append("Aucune clause applicable au type de sinistre declare.")
    elif incident_type == "collision" and policy_ev and not policy_ev.attributes["has_collision_coverage"]:
        issues.append("La police ne comporte pas de garantie collision applicable.")

    # Clamp score to [0, 1]
    base_points = 8 if signals or not issues else 0
    total = min(100, base_points + sum(item.points for item in card))
    score = total / 100

    # Determine consistency status & fraud risk level
    if signals:
        status = "inconsistent"
        risk_level = "high" if score >= 0.60 else "medium"
        # Attach Clause C-04 evidence when material contradictions exist
        c04 = clauses.get("C-04")
        if c04:
            extra_evidences.append(
                EvidenceItem(
                    evidence_id="ev-contract-c-04",
                    source_type="contract",
                    source_ref=f"{c04['file']}#C-04",
                    claim=f"Clause C-04 ({c04['title']}) : {c04['body']}",
                    confidence=0.98,
                    attributes={"clause_id": "C-04", "title": c04["title"], "kind": c04["kind"]},
                )
            )
    elif issues:
        status = "ambiguous"
        risk_level = "unknown"
        score = 0.0
    else:
        status = "consistent"
        risk_level = "low"

    return (
        FraudAssessment(score=score, total_points=total, base_points=base_points, scorecard=card, signals=signals, risk_level=risk_level),
        ConsistencyReport(status=status, issues=issues),
        extra_evidences,
    )
