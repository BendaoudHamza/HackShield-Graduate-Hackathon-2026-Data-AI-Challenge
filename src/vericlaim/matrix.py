"""Cross-modal contradiction matrix (owner: AI) - innovation #1.

Every pair of sources (form, estimate, image, policy) x field gets a status:
OK / CONFLICT / UNKNOWN (a side is missing or unusable) / EXCLUDED. Built from the
EvidenceStore only, so a reviewer sees at a glance what agrees, what conflicts, what is unknown.
"""
from __future__ import annotations

from .arbiter import EXCLUDED_TYPES
from .consistency import severity_evidence
from .schemas import EvidenceStore, MatrixCell

ICON = {"OK": "OK", "CONFLICT": "XX", "UNKNOWN": "??", "EXCLUDED": "--"}


def _codes(store: EvidenceStore) -> set[str]:
    return {d.code for d in store.consistency.details}


AMBIGUOUS = {"DATE_YEAR_TYPO"}  # shown as UNKNOWN: needs a human confirmation, not a contradiction


def _cell(store, pair, check, code, have_all, ok_msg, ids) -> MatrixCell:
    codes = (code,) if isinstance(code, str) else code
    issue = next((d for d in store.consistency.details if d.code in codes), None)
    if issue:
        return MatrixCell(pair=pair, check=check, status="UNKNOWN" if issue.code in AMBIGUOUS else "CONFLICT",
                          detail=issue.message, evidence_ids=ids)
    if not have_all:
        return MatrixCell(pair=pair, check=check, status="UNKNOWN",
                          detail="Piece manquante ou inutilisable : verification impossible.", evidence_ids=[])
    return MatrixCell(pair=pair, check=check, status="OK", detail=ok_msg, evidence_ids=ids)


def build_matrix(store: EvidenceStore) -> list[MatrixCell]:
    has = store.ids().__contains__
    imgs = [e for e in store.evidences if e.source_type == "image" and not e.attributes.get("error")]
    cells = [
        _cell(store, "form x estimate", "date", ("DATE_ORDER", "DATE_YEAR_TYPO"), has("ev-pdf-estimate-date") and has("ev-form-incident-date"),
              "Le devis est posterieur ou egal au sinistre.", ["ev-pdf-estimate-date", "ev-form-incident-date"]),
        _cell(store, "form x estimate", "amount", "AMOUNT_MISMATCH", has("ev-pdf-estimate-amount") and has("ev-form-declared-amount"),
              "Montant declare et devis concordent (tolerance 10 %).", ["ev-form-declared-amount", "ev-pdf-estimate-amount"]),
        _cell(store, "form x image", "damage", "IMAGE_NO_DAMAGE", bool(imgs),
              "Au moins une image montre un dommage compatible.", [e.evidence_id for e in imgs]),
        _cell(store, "estimate x image", "amount vs severity", "AMOUNT_VS_SEVERITY",
              severity_evidence(store) is not None and (has("ev-pdf-estimate-amount") or has("ev-form-declared-amount")),
              "Montant plausible au regard de la gravite visible sur la photo.", [e.evidence_id for e in imgs]),
        _cell(store, "form x policy", "period", "OUT_OF_PERIOD", has("ev-policy-period"),
              "Sinistre dans la periode de validite.", ["ev-form-incident-date", "ev-policy-period"]),
    ]
    if any(e.attributes.get("phash") for e in imgs):
        cells.insert(-1, _cell(store, "image x other claims", "photo reuse", "PHOTO_REUSE", True,
                               "Photo jamais vue sur un autre dossier.", [e.evidence_id for e in imgs]))
    if store.attr("ev-form-incident-type", "incident_type") in EXCLUDED_TYPES:
        cells.append(MatrixCell(pair="form x policy", check="coverage", status="EXCLUDED",
                                detail="Type de sinistre exclu de la garantie (C-02).",
                                evidence_ids=["ev-form-incident-type", "ev-policy-coverage"]))
    else:
        ok = "collision_damage" in store.attr("ev-policy-coverage", "coverage", [])
        cells.append(MatrixCell(pair="form x policy", check="coverage", status="OK" if ok else "CONFLICT",
                                detail="Garantie collision_damage presente." if ok else "Garantie collision_damage absente.",
                                evidence_ids=["ev-policy-coverage"]))
    return cells


def render_matrix(store: EvidenceStore) -> str:
    lines = [f"# Matrice de contradictions - {store.claim_id}", "",
             "| Paire | Controle | Statut | Detail |", "|---|---|---|---|"]
    for c in store.matrix:
        lines.append(f"| {c.pair} | {c.check} | **{ICON[c.status]} {c.status}** | {c.detail} |")
    n = {s: sum(c.status == s for c in store.matrix) for s in ("OK", "CONFLICT", "UNKNOWN", "EXCLUDED")}
    lines += ["", f"Bilan : {n['OK']} OK, {n['CONFLICT']} conflit(s), {n['UNKNOWN']} inconnu(s), {n['EXCLUDED']} exclu(s)."]
    return "\n".join(lines) + "\n"
