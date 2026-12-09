"""Agent agrégateur de fraude — score 0-100 explicable.

Composition du score (fusion documentée, aucune étape boîte noire) :
  1. Signaux par règles (incohérences de dates, montants, zones, pièces
     manquantes, police récente…) — chaque signal est nommé et cité ;
  2. Modèle ML RandomForest entraîné sur le dataset Kaggle CC0
     (15 420 dossiers) — probabilité de fraude + facteurs dominants ;
  3. Fusion pondérée : 50 % ML / 50 % règles, plafonnée, exprimée sur
     100. Le score N'EST JAMAIS une preuve de fraude : au-delà du seuil
     de revue il déclenche un routage `fraud_review` (clause C-04).
"""
from __future__ import annotations

import time
from datetime import date
from typing import Any

import numpy as np

from app.config import settings
from app.ml.fraud_model import claim_feature_vector, load_fraud_model
from app.pipeline.context import ClaimContext
from app.schemas.decision import FraudFactor
from app.schemas.evidence_store import EvidenceItem

RULE_WEIGHTS = {
    "amount_mismatch": 0.30,
    "zone_mismatch": 0.22,
    "date_incoherence": 0.22,
    "delayed_declaration": 0.12,
    "police_report_missing_high_amount": 0.16,
    "fresh_policy_claim": 0.18,
    "high_amount_no_support": 0.14,
    "vehicle_id_incoherence": 0.14,
}
STRONG_THRESHOLD = 0.16


def _safe_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None


def rule_signals(ctx: ClaimContext) -> tuple[list[dict[str, Any]], float]:
    """Détecte les anomalies par règles ; retourne (signaux, sous-score).

    Les contradictions de montant et de date ne sont pertinentes que pour
    un sinistre de dommages (collision, vol, bris de vitre) : un devis de
    carrosserie joint à une panne mécanique est un recycage de pièce,
    pas un signal de fraude (c'est la couverture qui tranche, C-02).
    """
    signals: list[dict[str, Any]] = []
    score = 0.0

    incident = ctx.form.get("incident") or {}
    incident_type = str(incident.get("type", "")).lower()
    is_damage_claim = any(
        k in incident_type for k in ("collision", "theft", "vol", "glass", "vitre", "fire", "incendie")
    )

    incident_date = _safe_date(incident.get("date"))
    declared_at = _safe_date(str(ctx.form.get("declared_at", ""))[:10])
    estimate_date = _safe_date(ctx.estimate_fields.get("estimate_date"))
    # Le montant déclaré peut être au niveau racine du formulaire ou dans incident
    declared_amount = incident.get("estimated_amount_eur")
    if not isinstance(declared_amount, (int, float)):
        declared_amount = ctx.form.get("estimated_amount_eur")
    estimate_amount = ctx.estimate_fields.get("amount_eur")

    # 1. Écart de montant déclaré / devis (sinistres de dommages) -------
    if is_damage_claim and isinstance(declared_amount, (int, float)) \
            and isinstance(estimate_amount, (int, float)):
        gap = abs(float(declared_amount) - float(estimate_amount))
        ratio = gap / max(float(estimate_amount), 1.0)
        if ratio >= 2.5 or gap >= 3000:
            signals.append({
                "code": "amount_mismatch",
                "severity": "high",
                "message": (
                    f"Montant déclaré ({declared_amount:.0f} EUR) très supérieur "
                    f"au devis ({estimate_amount:.0f} EUR) : écart de {gap:.0f} EUR "
                    f"({ratio:.1f}x) — inflation potentielle."
                ),
                "citations": ["ev-form-declared-amount", "ev-doc-estimate-amount"],
            })
            score += RULE_WEIGHTS["amount_mismatch"]
        elif gap > settings.amount_tolerance_eur:
            signals.append({
                "code": "amount_mismatch",
                "severity": "low",
                "message": (
                    f"Écart modéré entre montant déclaré ({declared_amount:.0f} EUR) "
                    f"et devis ({estimate_amount:.0f} EUR)."
                ),
                "citations": ["ev-form-declared-amount", "ev-doc-estimate-amount"],
            })
            score += RULE_WEIGHTS["amount_mismatch"] * 0.3

    # 2. Incohérence de dates (sinistres de dommages) -------------------
    if is_damage_claim and incident_date and estimate_date:
        if estimate_date < incident_date:
            signals.append({
                "code": "date_incoherence",
                "severity": "high",
                "message": (
                    f"Le devis ({estimate_date}) est antérieur à la date du "
                    f"sinistre déclarée ({incident_date}) — chronologie impossible."
                ),
                "citations": ["ev-form-incident-date", "ev-doc-estimate-date"],
            })
            score += RULE_WEIGHTS["date_incoherence"]
        elif estimate_date and declared_at and estimate_date > declared_at:
            signals.append({
                "code": "date_incoherence",
                "severity": "medium",
                "message": (
                    f"Le devis ({estimate_date}) est postérieur à la déclaration "
                    f"({declared_at})."
                ),
                "citations": ["ev-doc-estimate-date"],
            })
            score += RULE_WEIGHTS["date_incoherence"] * 0.5

    # 3. Déclaration tardive ---------------------------------------------
    if incident_date and declared_at:
        gap_days = (declared_at - incident_date).days
        if gap_days > settings.date_gap_days:
            signals.append({
                "code": "delayed_declaration",
                "severity": "medium",
                "message": (
                    f"Déclaration effectuée {gap_days} jours après le sinistre "
                    f"declared (>{settings.date_gap_days} j)."
                ),
                "citations": ["ev-form-incident-date"],
            })
            score += RULE_WEIGHTS["delayed_declaration"]

    # 4. Divergence zones déclarées / observées (facettes canoniques) ---
    from app.pipeline.agents.zones import canonical_zone, describe_zones

    declared_zones_text: set[str] = set()
    for e in ctx.store.evidences:
        if e.evidence_id == "ev-form-declared-zones":
            declared_zones_text |= {str(z) for z in e.attributes.get("declared_zones", [])}
    for f in ctx.estimate_fields.get("damaged_zones", []):
        declared_zones_text.add(str(f))
    observed_zones_text: set[str] = set()
    for e in ctx.store.evidences:
        if e.source_type == "image" and e.attributes.get("detected"):
            observed_zones_text.add(str(e.attributes.get("zone", "")))
    declared_facets: set[str] = set()
    for z in declared_zones_text:
        declared_facets |= canonical_zone(z)
    observed_facets: set[str] = set()
    for z in observed_zones_text:
        observed_facets |= canonical_zone(z)
    if declared_facets and observed_facets and not (declared_facets & observed_facets):
        signals.append({
            "code": "zone_mismatch",
            "severity": "high",
            "message": (
                f"Zones déclarées ({describe_zones(declared_facets)}) et zones "
                f"observées sur images ({describe_zones(observed_facets)}) "
                "ne se recoupent pas."
            ),
            "citations": ["ev-form-declared-zones", "ev-image-00"],
        })
        score += RULE_WEIGHTS["zone_mismatch"]

    # 5. Montant élevé sans rapport de police -----------------------------
    if isinstance(declared_amount, (int, float)) and declared_amount >= 5000:
        if ctx.form.get("police_report_filed") is False:
            signals.append({
                "code": "police_report_missing_high_amount",
                "severity": "medium",
                "message": (
                    f"Sinistre de {declared_amount:.0f} EUR sans rapport de police "
                    "déclaré."
                ),
                "citations": ["ev-form-declared-amount"],
            })
            score += RULE_WEIGHTS["police_report_missing_high_amount"]

    # 6. Sinistre déclaré très peu de temps après souscription -----------
    if ctx.policy.effective_from and incident_date:
        try:
            days_active = (incident_date - _safe_date(ctx.policy.effective_from)).days
            if 0 <= days_active <= 7:
                signals.append({
                    "code": "fresh_policy_claim",
                    "severity": "high",
                    "message": (
                        f"Sinistre déclaré {days_active} jour(s) après la prise "
                        f"d'effet de la police ({ctx.policy.effective_from})."
                    ),
                    "citations": ["ev-form-incident-date"],
                })
                score += RULE_WEIGHTS["fresh_policy_claim"]
        except TypeError:
            pass

    # 7. Montant élevé sans devis ni image --------------------------------
    has_estimate = bool(ctx.estimate_fields.get("amount_eur"))
    has_image_damage = any(
        e.source_type == "image" and e.attributes.get("detected")
        for e in ctx.store.evidences
    )
    if isinstance(declared_amount, (int, float)) and declared_amount > 2000 \
            and not has_estimate and not has_image_damage:
        signals.append({
            "code": "high_amount_no_support",
            "severity": "medium",
            "message": (
                f"Montant élevé ({declared_amount:.0f} EUR) sans devis ni "
                "dommage détecté sur image pour l'étayer."
            ),
            "citations": ["ev-form-declared-amount"],
        })
        score += RULE_WEIGHTS["high_amount_no_support"]

    # 8. Incohérence d'identification du véhicule ------------------------
    doc_vehicle = ctx.estimate_fields.get("vehicle")
    form_vehicle = (ctx.form.get("vehicle") or {}).get("model")
    if doc_vehicle and form_vehicle and str(form_vehicle).lower() not in str(doc_vehicle).lower():
        if "fictif" not in str(doc_vehicle).lower() and "vc-" not in str(doc_vehicle).lower():
            signals.append({
                "code": "vehicle_id_incoherence",
                "severity": "medium",
                "message": (
                    f"Véhicule déclaré « {form_vehicle} » mais document « {doc_vehicle} »."
                ),
                "citations": ["ev-form-vehicle", "ev-doc-estimate-amount"],
            })
            score += RULE_WEIGHTS["vehicle_id_incoherence"]

    return signals, min(score, 1.0)


def ml_probability(ctx: ClaimContext) -> tuple[float | None, list[FraudFactor], list[str]]:
    """Probabilité de fraude du modèle + facteurs dominants explicables."""
    bundle = load_fraud_model()
    if bundle is None:
        return None, [], ["Modèle ML indisponible : score basé uniquement sur les règles."]
    features, used_defaults = claim_feature_vector(ctx)
    X = bundle["vectorizer"].transform([features])
    proba = float(bundle["model"].predict_proba(X)[0][1])

    # Attribution approximative : importance globale × écart à la médiane
    importances = bundle.get("feature_importances", [])
    names = bundle.get("feature_names", [])
    medians = bundle.get("feature_medians", {})
    factors: list[FraudFactor] = []
    if importances and names and proba > 0.05:
        contributions: list[tuple[str, float]] = []
        for name, imp in zip(names, importances):
            if name in medians and imp > 0.01:
                val = features.get(name)
                try:
                    dev = abs(float(val) - float(medians[name])) / (abs(float(medians[name])) + 1e-6)
                    contributions.append((name, float(imp) * min(dev, 3.0)))
                except (TypeError, ValueError):
                    continue
        contributions.sort(key=lambda x: -x[1])
        label_map = bundle.get("feature_labels", {})
        for name, contrib in contributions[:4]:
            factors.append(FraudFactor(
                feature=name,
                label=label_map.get(name, name),
                impact=round(contrib * 100, 2),
                direction="up",
                detail=(
                    f"Valeur du dossier : {features.get(name)} "
                    f"(médiane du portefeuille : {medians[name]})."
                ),
            ))
    if used_defaults:
        factors.append(FraudFactor(
            feature="used_defaults",
            label="Champs imputés (non fournis par le dossier)",
            impact=0.0,
            direction="up",
            detail=f"Imputations par valeur centrale du dataset : {', '.join(sorted(used_defaults))}.",
        ))
    return proba, factors, []


def process_fraud(ctx: ClaimContext) -> None:
    """Agrège règles + ML en un score 0-100 avec facteurs explicatifs."""
    started = time.perf_counter()

    signals_raw, rule_score = rule_signals(ctx)
    p_ml, factors, ml_notes = ml_probability(ctx)

    # Fusion « complément » : les règles croisées dominent (elles voient les
    # contradictions inter-documents que le modèle tabulaire ne peut pas
    # voir), le modèle ML comble le complément quand les règles sont muettes.
    # final = rules + (1 - rules) × ML  → documentée, bornée, explicable.
    if p_ml is not None:
        fused = rule_score + (1.0 - rule_score) * p_ml
        score_100 = round(100 * min(fused, 1.0), 1)
    else:
        score_100 = round(100 * rule_score, 1)

    signal_messages = [s["message"] for s in signals_raw]
    if signal_messages:
        signal_messages.append(
            "Un score de risque n'est pas une preuve de fraude : au-delà du seuil, "
            "le dossier est transmis en revue humaine (clause C-04)."
        )
    else:
        signal_messages = [
            "Aucune incohérence détectée entre la déclaration, les documents et "
            "les images ; le score reflète uniquement le modèle tabulaire et "
            "n'est pas une preuve de fraude."
        ]
    signal_messages.extend(ml_notes)

    ctx.store.fraud.score = round(score_100 / 100.0, 4)
    ctx.store.fraud.signals = signal_messages

    ctx.fraud_result = {
        "score_100": score_100,
        "rule_score": round(rule_score, 3),
        "ml_probability": round(p_ml, 4) if p_ml is not None else None,
        "rules": signals_raw,
        "factors": [f.model_dump() for f in factors],
        "ml_model": load_fraud_model()["meta"] if load_fraud_model() else None,
    }

    for s in signals_raw:
        cited = [c for c in s.get("citations", []) if ctx.store.get(c)]
        if cited:
            ctx.store.add_evidence(
                EvidenceItem(
                    # le contrat impose ^ev-[a-z0-9-]+$ : pas d'underscore
                    evidence_id=f"ev-fraud-signal-{str(s['code']).replace('_', '-')}",
                    source_type="form",
                    source_ref="fraud-agent#rules",
                    claim=f"Signal de risque : {s['message']}",
                    confidence=0.85 if s["severity"] == "high" else 0.75,
                    attributes={"code": s["code"], "severity": s["severity"],
                                "citations": cited},
                )
            )

    ctx.timing("fraud_agent", (time.perf_counter() - started) * 1000)
    ctx.log("fraud_assessed", score=score_100, n_signals=len(signals_raw),
            ml=p_ml is not None)
