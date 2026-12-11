"""Les citations soutiennent-elles la conclusion ? (RESULTS_EXPECTATIONS.md, EVALUATOR_GUIDE.md, etape 3)

Le validateur de citations (citations.py) verifie qu'une preuve citee EXISTE. Ce module verifie en plus,
par des regles deterministes, que le CONTENU de chaque preuve citee va dans le sens de la decision :

- clause : sa fonction dans le contrat doit correspondre a la decision (C-05 franchise pour un dossier
  couvert, C-02 exclusion pour un refus, C-03 preuve manquante pour une revue humaine, C-04 pour une
  contradiction) ;
- preuve : ses attributs doivent appuyer la decision (ex. un dossier couvert ne peut pas s'appuyer sur
  une image "aucun dommage" ni sur une periode "hors police") ; une preuve qui fonde un signal ou une
  incoherence soutient une decision de revue.

C'est une verification automatique par regles, pas un jugement humain : elle detecte une citation hors
sujet ou contraire a la decision, pas une nuance de formulation.
"""
from __future__ import annotations

from vericlaim.agents.checks import COVERAGE_FOR_INCIDENT, run_checks
from vericlaim.schemas import Decision, Evidence

# Fonction de chaque clause du contrat synthetique (contracts/auto-policy-synthetic.md).
CLAUSE_ROLE = {
    "C-01": "garantie collision : dates de la police et dommage coherent",
    "C-02": "exclusion : panne mecanique sans collision",
    "C-03": "preuve manquante : revue humaine, pas une fraude",
    "C-04": "contradictions materielles : revue fraude",
    "C-05": "franchise deduite du montant",
}


def _incident_type(evs: dict[str, Evidence]) -> str | None:
    e = evs.get("ev-form-incident-type")
    return e.attributes.get("incident_type") if e else None


def _is_covered_type(evs: dict[str, Evidence]) -> bool | None:
    cov = evs.get("ev-policy-coverage")
    itype = _incident_type(evs)
    if cov is None or itype is None:
        return None
    need = COVERAGE_FOR_INCIDENT.get(itype)
    return need is not None and need in cov.attributes.get("coverage", [])


def _in_period(evs: dict[str, Evidence]) -> bool | None:
    p = evs.get("ev-policy-period")
    return None if p is None else p.attributes.get("incident_in_period")


def _missing_or_failed(evs: dict[str, Evidence], d: Decision) -> bool:
    att = evs.get("ev-form-attachments")
    if att and (not att.attributes.get("has_repair_estimate", True) or att.attributes.get("issues")):
        return True
    if any(x.value in ("invalid_input", "low_quality", "extraction_failed") for x in d.errors):
        return True
    return any(e.source_type == "image" and e.attributes.get("status") in ("low_quality", "extraction_failed")
               for e in evs.values())


SUPPORTS, CONTEXT, CONTRADICTS = "soutient", "contexte", "contredit"


def _clause(cid: str, d: Decision, evs: dict[str, Evidence], has_findings: bool, indicative: bool) -> tuple[str, str]:
    covered_type, in_period = _is_covered_type(evs), _in_period(evs)
    if d.decision == "covered":
        if cid in ("C-01", "C-05"):
            return SUPPORTS, CLAUSE_ROLE[cid]
        return CONTRADICTS, f"{cid} ne fonde pas une acceptation"
    if d.decision == "not_covered":
        if cid == "C-02":
            ok = covered_type is False or _incident_type(evs) == "mechanical_failure"
            return (SUPPORTS, "type de sinistre exclu ou non garanti") if ok else (CONTRADICTS, "aucune exclusion applicable")
        if cid == "C-01":
            ok = in_period is False or covered_type is False
            return (SUPPORTS, "hors periode ou garantie absente") if ok else (CONTEXT, CLAUSE_ROLE[cid])
        return CONTRADICTS, f"{cid} ne fonde pas un refus"
    # decision indeterminee : revue humaine ou fraude
    if cid == "C-03":
        return (SUPPORTS, "une piece manque ou est inexploitable") if _missing_or_failed(evs, d) \
            else (CONTEXT, "aucune piece ne manque")
    if cid == "C-04":
        return (SUPPORTS, "contradictions ou signaux releves") if has_findings else (CONTRADICTS, "aucun signal")
    if cid == "C-01":
        return SUPPORTS, "le dommage doit etre coherent avec l'evenement declare : a verifier"
    if cid == "C-05":
        return (SUPPORTS, "montant indicatif apres franchise") if indicative else (CONTEXT, CLAUSE_ROLE[cid])
    if cid == "C-02":
        return (SUPPORTS, "exclusion possible a verifier") if _incident_type(evs) == "mechanical_failure" \
            else (CONTEXT, CLAUSE_ROLE[cid])
    return CONTRADICTS, "clause inconnue"


def _for_coverage(e: Evidence, evs: dict[str, Evidence], finding_ids: set[str]) -> tuple[str, str]:
    """Preuve citee a l'appui d'une couverture (decision 'couvert' ou montant indicatif)."""
    a, eid = e.attributes, e.evidence_id
    if e.source_type == "image":
        return (SUPPORTS, "dommage visible sur la photo") if a.get("damage_detected") \
            else (CONTRADICTS, "la photo ne montre pas de dommage")
    if eid == "ev-policy-period":
        return (SUPPORTS, "sinistre dans la periode de la police") if a.get("incident_in_period") \
            else (CONTRADICTS, "sinistre hors periode")
    if eid in ("ev-policy-coverage", "ev-form-incident-type"):
        return (SUPPORTS, "la police garantit ce type de sinistre") if _is_covered_type(evs) \
            else (CONTRADICTS, "type de sinistre non garanti")
    if eid.endswith("-amount") and e.source_type in ("pdf", "document"):
        return (SUPPORTS, "montant du devis") if a.get("amount_eur") is not None else (CONTRADICTS, "montant absent")
    if eid == "ev-policy-deductible":
        return SUPPORTS, "franchise de la police"
    if eid == "ev-form-incident-date":
        return SUPPORTS, "date du sinistre"
    return CONTEXT, "element du dossier"


def _evidence(e: Evidence, d: Decision, evs: dict[str, Evidence], finding_ids: set[str], indicative: bool) -> tuple[str, str]:
    a, eid = e.attributes, e.evidence_id
    if d.decision == "covered":
        if eid in finding_ids and e.source_type != "image":
            return CONTRADICTS, "preuve d'une incoherence citee pour accepter"
        return _for_coverage(e, evs, finding_ids)
    if d.decision == "not_covered":
        if eid in ("ev-form-incident-type", "ev-policy-coverage"):
            return (SUPPORTS, "type de sinistre non garanti par la police") if _is_covered_type(evs) is False \
                else (CONTEXT, "garantie presente")
        if eid in ("ev-policy-period", "ev-form-incident-date"):
            return (SUPPORTS, "sinistre hors periode") if _in_period(evs) is False else (CONTEXT, "dans la periode")
        return CONTEXT, "element du dossier"
    # revue humaine ou fraude : le motif de revue d'abord, puis le montant indicatif eventuel
    if eid in finding_ids:
        return SUPPORTS, "fonde un signal ou une incoherence"
    if eid == "ev-form-attachments":
        return (SUPPORTS, "piece manquante ou inexploitable") if _missing_or_failed(evs, d) else (CONTEXT, "pieces jointes")
    if e.source_type == "image" and (a.get("status") in ("low_quality", "extraction_failed") or not a.get("damage_detected")):
        return SUPPORTS, "photo inexploitable ou sans dommage visible"
    if indicative:
        st, why = _for_coverage(e, evs, finding_ids)
        return (SUPPORTS, f"montant indicatif : {why}") if st == SUPPORTS else (st, why)
    return CONTEXT, "contexte du dossier (ne fonde pas la revue a lui seul)"


def check_support(decision: Decision, evidences: list[Evidence]) -> list[dict]:
    """Une ligne par citation : {citation, statut (soutient | contexte | contredit), soutient, motif}."""
    evs = {e.evidence_id: e for e in evidences}
    findings = run_checks(evidences)
    finding_ids = {i for f in findings for i in f.evidence_ids}
    indicative = decision.decision == "undetermined" and "C-05" in decision.citations
    out = []
    for c in decision.citations:
        if c.startswith("C-"):
            st, why = _clause(c, decision, evs, bool(findings), indicative)
        elif c in evs:
            st, why = _evidence(evs[c], decision, evs, finding_ids, indicative)
        else:
            st, why = CONTRADICTS, "preuve absente de l'EvidenceStore"
        out.append({"citation": c, "statut": st, "soutient": st == SUPPORTS, "motif": why})
    return out
