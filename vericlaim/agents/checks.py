"""Controles croises entre modalites, partages par l'agregateur de fraude et l'auditeur de coherence.

Chaque controle lit UNIQUEMENT des preuves (jamais les pieces brutes) et renvoie des
`Finding` : un code stable, un message lisible, les evidence_id qui le justifient,
sa nature (contradiction materielle ou simple ambiguite) et son poids de fraude.

Poids de fraude (a justifier dans le rapport, ils ne sont pas appris) :
- devis date avant le sinistre ............ 0.35 (contradiction temporelle forte)
- montant declare >> montant du devis ..... 0.30 (sur-declaration)
- gravite declaree > gravite visible ....... 0.20 (description incoherente avec l'image)
- dommage declare non visible sur l'image .. 0.15
- texte suspect dans un document ........... 0.15 (tentative d'injection)
- circonstances invérifiables (nuit, "allege") 0.10
- police recente (< 180 jours) ............. 0.10
Une piece manquante n'est PAS un signal de fraude (clause C-03) : c'est une ambiguite.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from vericlaim.schemas import Evidence
from vericlaim.utils import parse_date

AMOUNT_RATIO_THRESHOLD = 1.5     # montant declare / devis au-dela duquel on signale
RECENT_POLICY_DAYS = 180

SEVERITY_RANK = {"none": 0, "minor": 1, "moderate": 2, "major": 3, "severe": 3}

# Type de sinistre -> garantie necessaire dans la police. None = aucune garantie dommages (exclusion).
COVERAGE_FOR_INCIDENT = {
    "collision": "collision_damage",
    "theft": "theft",
    "glass": "glass",
    "glass_breakage": "glass",
    "mechanical_failure": None,
}
# Type de sinistre -> nature de reparation attendue sur un devis pertinent.
REPAIR_KIND_FOR_INCIDENT = {
    "collision": {"bodywork"},
    "glass": {"bodywork", "other"},
    "glass_breakage": {"bodywork", "other"},
    "theft": {"bodywork", "other"},
    "mechanical_failure": {"other"},
}
# Zones declarees (form_agent) -> mots attendus dans la zone de l'image ou du devis.
ZONE_HINTS = {
    "front": ["avant", "pare-chocs", "capot", "front"],
    "rear": ["arriere", "coffre", "rear"],
    "lateral": ["portiere", "aile", "lateral", "flanc", "gauche", "droite", "door"],
}


@dataclass
class Finding:
    code: str
    message: str
    evidence_ids: list[str]
    kind: str                 # "material" (contradiction) ou "ambiguity"
    fraud_weight: float = 0.0
    confidence: float = 1.0   # confiance des preuves sous-jacentes (min)

    def as_text(self) -> str:
        return f"{self.code}: {self.message} [{', '.join(self.evidence_ids)}]"


@dataclass
class Estimate:
    """Un devis reconstitue a partir des preuves ev-pdf-<stem>-*."""
    prefix: str
    amount: Evidence | None = None
    date: Evidence | None = None
    zone: Evidence | None = None
    suspicious: Evidence | None = None
    others: list[Evidence] = field(default_factory=list)

    @property
    def kind(self) -> str | None:
        return self.zone.attributes.get("repair_kind") if self.zone else None


@dataclass
class Facts:
    """Vue structuree de l'EvidenceStore, utilisee par tous les controles."""
    by_id: dict[str, Evidence]
    incident_type: str | None
    incident_date: object
    declared_amount: float | None
    declared_severity: str | None
    declared_zones: list[str]
    circumstances: list[str]
    policy_coverage: list[str]
    policy_age_days: int | None
    incident_in_period: bool | None
    attachment_issues: list[str]
    images: list[Evidence]          # preuves image sur le dommage (pas la qualite)
    image_quality: list[Evidence]
    estimates: list[Estimate]

    @property
    def required_coverage(self) -> str | None:
        return COVERAGE_FOR_INCIDENT.get(self.incident_type or "", None)

    @property
    def potentially_covered(self) -> bool:
        """Le type de sinistre correspond a une garantie souscrite et la date est dans la periode."""
        req = self.required_coverage
        return bool(req and req in self.policy_coverage and self.incident_in_period is not False)

    @property
    def relevant_estimates(self) -> list[Estimate]:
        expected = REPAIR_KIND_FOR_INCIDENT.get(self.incident_type or "", {"bodywork", "other"})
        return [e for e in self.estimates if e.amount is not None and (e.kind is None or e.kind in expected)]

    @property
    def irrelevant_estimates(self) -> list[Estimate]:
        expected = REPAIR_KIND_FOR_INCIDENT.get(self.incident_type or "", {"bodywork", "other"})
        return [e for e in self.estimates if e.kind is not None and e.kind not in expected]

    @property
    def damage_images(self) -> list[Evidence]:
        return [e for e in self.images if e.attributes.get("damage_detected")]


def _attr(by_id: dict[str, Evidence], eid: str, key: str, default=None):
    e = by_id.get(eid)
    return e.attributes.get(key, default) if e else default


def extract_facts(evidences: list[Evidence]) -> Facts:
    by_id = {e.evidence_id: e for e in evidences}
    estimates: dict[str, Estimate] = {}
    images, quality = [], []
    for e in evidences:
        if e.source_type == "pdf" and e.evidence_id.startswith("ev-pdf-"):
            for suffix, slot in (("-amount", "amount"), ("-date", "date"), ("-zone", "zone"),
                                 ("-suspicious-text", "suspicious")):
                if e.evidence_id.endswith(suffix):
                    prefix = e.evidence_id[: -len(suffix)]
                    est = estimates.setdefault(prefix, Estimate(prefix))
                    setattr(est, slot, e)
                    break
            else:
                prefix = e.evidence_id.rsplit("-", 1)[0]
                estimates.setdefault(prefix, Estimate(prefix)).others.append(e)
        elif e.source_type == "image":
            (quality if e.evidence_id.endswith("-quality") else images).append(e)

    return Facts(
        by_id=by_id,
        incident_type=_attr(by_id, "ev-form-incident-type", "incident_type"),
        incident_date=parse_date(_attr(by_id, "ev-form-incident-date", "incident_date")),
        declared_amount=_attr(by_id, "ev-form-declared-amount", "amount_eur"),
        declared_severity=_attr(by_id, "ev-form-description", "declared_severity"),
        declared_zones=_attr(by_id, "ev-form-description", "declared_zones", []) or [],
        circumstances=_attr(by_id, "ev-form-description", "circumstances", []) or [],
        policy_coverage=_attr(by_id, "ev-policy-coverage", "coverage", []) or [],
        policy_age_days=_attr(by_id, "ev-policy-period", "policy_age_days"),
        incident_in_period=_attr(by_id, "ev-policy-period", "incident_in_period"),
        attachment_issues=_attr(by_id, "ev-form-attachments", "issues", []) or [],
        images=images,
        image_quality=quality,
        estimates=list(estimates.values()),
    )


def _conf(*evs: Evidence | None) -> float:
    vals = [e.confidence for e in evs if e is not None]
    return min(vals) if vals else 1.0


def _zone_matches(zone_text: str, declared: list[str]) -> bool:
    t = (zone_text or "").lower()
    return any(h in t for d in declared for h in ZONE_HINTS.get(d, []))


def run_checks(evidences: list[Evidence]) -> list[Finding]:
    f = extract_facts(evidences)
    out: list[Finding] = []
    date_ev = f.by_id.get("ev-form-incident-date")
    amount_ev = f.by_id.get("ev-form-declared-amount")
    desc_ev = f.by_id.get("ev-form-description")

    # --- Devis : pertinence, date, montant, texte suspect ---------------------
    for est in f.irrelevant_estimates:
        ids = [e.evidence_id for e in (est.zone, est.amount) if e]
        out.append(Finding("irrelevant_document",
                           f"le devis ({est.kind or 'nature inconnue'}) ne correspond pas a un sinistre "
                           f"'{f.incident_type}' ; il n'est pas utilise pour le montant ni pour la fraude",
                           ids, "ambiguity"))
    for est in f.estimates:
        if est.suspicious:
            out.append(Finding("suspicious_document_text",
                               "le document contient des instructions adressees a un systeme automatique",
                               [est.suspicious.evidence_id], "material", 0.15, est.suspicious.confidence))
    for est in f.relevant_estimates:
        est_date = parse_date(est.date.attributes.get("estimate_date")) if est.date else None
        if est_date and f.incident_date and est_date < f.incident_date:
            out.append(Finding("estimate_before_incident",
                               f"le devis est date du {est_date} alors que le sinistre est declare le {f.incident_date}",
                               [date_ev.evidence_id, est.date.evidence_id], "material", 0.35,
                               _conf(date_ev, est.date)))
        est_amount = est.amount.attributes.get("amount_eur")
        if f.declared_amount and est_amount and f.declared_amount > AMOUNT_RATIO_THRESHOLD * est_amount:
            ratio = f.declared_amount / est_amount
            out.append(Finding("amount_gap",
                               f"montant declare {f.declared_amount:.0f} EUR = {ratio:.1f} x le devis "
                               f"({est_amount:.0f} EUR)",
                               [amount_ev.evidence_id, est.amount.evidence_id], "material", 0.30,
                               _conf(amount_ev, est.amount)))
        if est.zone and f.damage_images:
            rz = est.zone.attributes.get("repair_zone", "") or ""
            img_zones = [(e, e.attributes.get("zone")) for e in f.damage_images if e.attributes.get("zone")]
            words = {w for w in rz.lower().replace(",", " ").split() if len(w) > 3}
            if img_zones and not any(words & set(z.lower().split()) for _, z in img_zones):
                out.append(Finding("zone_mismatch",
                                   f"la zone du devis ({rz}) ne recoupe pas la zone visible sur l'image",
                                   [est.zone.evidence_id] + [e.evidence_id for e, _ in img_zones], "ambiguity"))

    # --- Description declaree vs image ----------------------------------------
    if f.declared_severity and f.damage_images:
        worst = max(f.damage_images, key=lambda e: SEVERITY_RANK.get(e.attributes.get("severity", "none"), 0))
        seen = worst.attributes.get("severity", "none")
        if SEVERITY_RANK.get(f.declared_severity, 0) > SEVERITY_RANK.get(seen, 0):
            out.append(Finding("severity_mismatch",
                               f"gravite declaree '{f.declared_severity}' mais l'image montre un dommage '{seen}'",
                               [desc_ev.evidence_id, worst.evidence_id], "material", 0.20, _conf(desc_ev, worst)))
    if f.images and not f.damage_images:
        concerned = ([e for e in f.images if _zone_matches(e.attributes.get("zone", ""), f.declared_zones)]
                     if f.declared_zones else [])
        if not concerned and f.potentially_covered:
            # Vraie photo : le detecteur ne localise pas la piece du vehicule (pas d'attribut "zone").
            # Si aucune photo ne montre de dommage, on ne peut pas confirmer le sinistre declare.
            concerned = [e for e in f.images if not e.attributes.get("zone")]
        if concerned and desc_ev is not None:
            out.append(Finding("declared_damage_not_visible",
                               f"dommage declare ({', '.join(f.declared_zones) or f.incident_type}) mais "
                               "aucune image ne montre de dommage notable",
                               [desc_ev.evidence_id] + [e.evidence_id for e in concerned], "ambiguity", 0.15,
                               _conf(desc_ev, *concerned)))

    # --- Contexte ------------------------------------------------------------
    if {"overnight", "alleged"} & set(f.circumstances):
        out.append(Finding("unverifiable_circumstances",
                           f"circonstances difficilement verifiables ({', '.join(f.circumstances)})",
                           [desc_ev.evidence_id], "ambiguity", 0.10, _conf(desc_ev)))
    if f.policy_age_days is not None and 0 <= f.policy_age_days < RECENT_POLICY_DAYS:
        out.append(Finding("recent_policy",
                           f"sinistre {f.policy_age_days} jours apres le debut de la police",
                           ["ev-policy-period"], "ambiguity", 0.10))

    if f.incident_in_period is None and "ev-policy-period" in f.by_id:
        out.append(Finding("policy_period_unknown", "dates de validite de la police non fournies",
                           ["ev-policy-period"], "ambiguity"))

    # --- Pieces manquantes ou inexploitables (C-03, pas de la fraude) ----------
    if f.attachment_issues:
        out.append(Finding("attachment_issue", "; ".join(f.attachment_issues), ["ev-form-attachments"], "ambiguity"))
    if f.potentially_covered:
        if not f.relevant_estimates:
            out.append(Finding("missing_repair_estimate", "aucun devis de reparation exploitable",
                               ["ev-form-attachments"], "ambiguity"))
        if not f.images:
            out.append(Finding("missing_damage_image", "aucune image exploitable du dommage",
                               ["ev-form-attachments"] + [e.evidence_id for e in f.image_quality], "ambiguity"))
    for q in f.image_quality:
        if q.attributes.get("usable") is False:
            out.append(Finding("low_quality_image", q.claim, [q.evidence_id], "ambiguity"))
    return out


def evidence_sufficient(evidences: list[Evidence]) -> bool:
    """Assez de preuves pour juger la fraude ? (sinon risque 'unknown').

    Si le sinistre ne peut pas etre couvert (exclusion, hors periode), les controles de montant
    sont sans objet : on considere l'evaluation possible avec les preuves presentes.
    """
    f = extract_facts(evidences)
    if not f.potentially_covered:
        return True
    return bool(f.relevant_estimates and f.images)
