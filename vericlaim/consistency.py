"""Auditeur de coherence : croise les preuves des differentes modalites.

Lit uniquement les preuves deja extraites (jamais les pieces brutes). Chaque
constat garde les evidence_id qui le fondent, pour etre cite par la fraude et l'arbitre.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import Consistency, Evidence
from .text_utils import parse_date, zones_compatible

AMOUNT_RATIO_MATERIAL = 1.5   # au-dela : contradiction materielle (C-04)
AMOUNT_RATIO_MINOR = 1.2
LATE_DECLARATION_DAYS = 30

# controles indispensables pour accepter automatiquement un sinistre (C-01 : dommage
# coherent avec l'evenement declare). S'ils ne peuvent pas s'executer -> revue humaine.
ESSENTIAL_CHECKS = ("estimate_chronology", "amount_match", "zone_image_estimate")


@dataclass
class Finding:
    code: str
    message: str
    material: bool  # True = contradiction materielle, False = ambiguite
    evidence_ids: list[str] = field(default_factory=list)
    blocking: bool = True  # False = simple information (signal faible), ne rend pas le dossier ambigu


def _first(evs: list[Evidence], kind: str) -> Evidence | None:
    return next((e for e in evs if e.attributes.get("kind") == kind), None)


def _all(evs: list[Evidence], kind: str) -> list[Evidence]:
    return [e for e in evs if e.attributes.get("kind") == kind]


def _set(checks: dict, name: str, failed: bool) -> None:
    checks[name] = "failed" if failed or checks.get(name) == "failed" else "passed"


def audit(evidences: list[Evidence]) -> tuple[Consistency, list[Finding]]:
    f: list[Finding] = []
    checks: dict[str, str] = {c: "not_executed" for c in ESSENTIAL_CHECKS}
    inc_date_ev = _first(evidences, "incident_date")
    inc_date = parse_date(inc_date_ev.attributes["incident_date"]) if inc_date_ev else None
    declared_ev = _first(evidences, "declaration_date")
    desc_ev = _first(evidences, "description")
    amount_ev = _first(evidences, "declared_amount")
    images = _all(evidences, "image_damage")
    damaged_imgs = [e for e in images if e.attributes.get("damaged") is True]
    itype_ev = _first(evidences, "incident_type")
    itype = itype_ev.attributes.get("incident_type") if itype_ev else None

    # 0. pertinence des devis : un devis de carrosserie ne documente pas une panne mecanique.
    #    On le signale (ambiguite) et on ne le compare pas au montant declare,
    #    pour ne pas fabriquer un faux signal de fraude.
    unrelated: set[str] = set()
    if itype == "mechanical_failure":
        for est in _all(evidences, "estimate_zone"):
            if est.attributes.get("zones"):
                prefix = est.evidence_id.rsplit("-", 1)[0]
                unrelated.add(prefix)
                f.append(Finding("estimate_unrelated",
                                 "Le devis fourni porte sur de la carrosserie et ne documente pas la panne declaree.",
                                 False, [est.evidence_id, itype_ev.evidence_id]))
    related = lambda e: e.evidence_id.rsplit("-", 1)[0] not in unrelated  # noqa: E731

    # 1. chronologie devis / sinistre
    for est in filter(related, _all(evidences, "estimate_date")):
        d = parse_date(est.attributes["date"])
        if inc_date and d:
            _set(checks, "estimate_chronology", d < inc_date)
        if inc_date and d and d < inc_date:
            f.append(Finding("estimate_before_incident",
                             f"Le devis ({d}) est anterieur a la date de sinistre declaree ({inc_date}).",
                             True, [est.evidence_id, inc_date_ev.evidence_id]))

    # 2. chronologie declaration / sinistre
    if declared_ev and inc_date:
        d = parse_date(declared_ev.attributes["declared_at"])
        if d and d < inc_date:
            f.append(Finding("declared_before_incident",
                             f"La declaration ({d}) precede la date de sinistre ({inc_date}).",
                             True, [declared_ev.evidence_id, inc_date_ev.evidence_id]))
        elif d and (d - inc_date).days > LATE_DECLARATION_DAYS:
            f.append(Finding("late_declaration",
                             f"Declaration tardive : {(d - inc_date).days} jours apres le sinistre "
                             "(le contrat ne fixe pas de delai : information seulement).",
                             False, [declared_ev.evidence_id, inc_date_ev.evidence_id], blocking=False))

    # 3. montant declare / montant du devis
    if not amount_ev:
        checks["amount_match"] = "not_applicable"  # aucun montant declare a comparer
    else:
        declared = amount_ev.attributes["amount_eur"]
        for est in filter(related, _all(evidences, "estimate_amount")):
            doc = est.attributes["amount_eur"]
            if declared > 0 and doc > 0:
                ratio = max(declared, doc) / min(declared, doc)
                _set(checks, "amount_match", ratio >= AMOUNT_RATIO_MATERIAL)
                if ratio >= AMOUNT_RATIO_MATERIAL:
                    f.append(Finding("amount_mismatch",
                                     f"Montant declare ({declared:g} EUR) incoherent avec le devis ({doc:g} EUR), "
                                     f"ecart x{ratio:.1f}.", True, [amount_ev.evidence_id, est.evidence_id]))
                elif ratio >= AMOUNT_RATIO_MINOR:
                    f.append(Finding("amount_gap",
                                     f"Ecart modere entre montant declare ({declared:g}) et devis ({doc:g}).",
                                     False, [amount_ev.evidence_id, est.evidence_id]))

    # 4. zones : image endommagee vs devis
    for est in filter(related, _all(evidences, "estimate_zone")):
        ez = set(est.attributes.get("zones", []))
        for img in damaged_imgs:
            iz = set(img.attributes.get("zones", []))
            if ez and iz:  # le controle n'a de sens que si les deux zones sont connues
                _set(checks, "zone_image_estimate", not zones_compatible(ez, iz))
            if not zones_compatible(ez, iz):
                f.append(Finding("zone_mismatch_image_estimate",
                                 f"Zone du devis {sorted(ez)} differente de la zone endommagee visible {sorted(iz)}.",
                                 True, [est.evidence_id, img.evidence_id]))

    # 5. description vs images
    if desc_ev:
        dz = set(desc_ev.attributes.get("zones", []))
        if damaged_imgs:
            if dz and not any(zones_compatible(dz, set(i.attributes.get("zones", []))) for i in damaged_imgs):
                f.append(Finding("zone_mismatch_description_image",
                                 f"Zone declaree {sorted(dz)} absente des dommages visibles.",
                                 True, [desc_ev.evidence_id] + [i.evidence_id for i in damaged_imgs]))
            dsev = desc_ev.attributes.get("severity")
            isev = {i.attributes.get("severity") for i in damaged_imgs}
            if dsev == "severe" and not (isev & {"severe"}):
                f.append(Finding("severity_mismatch",
                                 f"Description de dommages majeurs, mais gravite visible {sorted(isev)}.",
                                 False, [desc_ev.evidence_id] + [i.evidence_id for i in damaged_imgs]))
        elif images and all(i.attributes.get("damaged") is False for i in images):
            covering = [i for i in images if zones_compatible(dz, set(i.attributes.get("zones", [])))]
            if covering:
                f.append(Finding("no_damage_visible",
                                 "Les photos de la zone declaree ne montrent aucun dommage notable.",
                                 False, [desc_ev.evidence_id] + [i.evidence_id for i in covering]))

    material = [x for x in f if x.material]
    blocking = [x for x in f if x.blocking]
    status = "inconsistent" if material else ("ambiguous" if blocking else "consistent")
    return Consistency(status=status, issues=[x.message for x in f], checks=checks), f
