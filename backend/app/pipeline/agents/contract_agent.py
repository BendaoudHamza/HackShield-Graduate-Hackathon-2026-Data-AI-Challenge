"""Agent raisonneur de contrat — recherche de clauses applicables (RAG).

Corpus : `data/synthetic-dataset/contracts/auto-policy-synthetic.md`
(clauses C-01 à C-05). Un contrat PDF fourni dans le dossier est aussi
indexé (découpage par titres).

Recherche hybride : BM25 lexical (rank_bm25) + cosinus TF-IDF, fusion par
somme pondérée, puis sélection top-k. Chaque clause retenue produit une
preuve `ev-contract-clause-<id>` avec `attributes.clause_id` — c'est ce qui
rend les citations C-xx vérifiables par le validateur d'EvidenceStore.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import date
from typing import Any

from app.pipeline.context import ClaimContext
from app.schemas.evidence_store import EvidenceItem

CLAUSE_HEADER_RE = re.compile(r"^##\s+Clause\s+(C-\d+)\s*[-–]\s*(.+)$", re.MULTILINE)


@dataclass
class Clause:
    clause_id: str
    title: str
    text: str
    source: str

    @property
    def keywords(self) -> list[str]:
        base = (self.title + " " + self.text).lower()
        return re.findall(r"[a-zà-ÿ]{3,}", base)


def parse_clauses_from_md(path: str) -> list[Clause]:
    """Découpe le contrat markdown par sections '## Clause C-xx - Titre'."""
    text = open(path, encoding="utf-8").read()
    matches = list(CLAUSE_HEADER_RE.finditer(text))
    clauses: list[Clause] = []
    for i, m in enumerate(matches):
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        clauses.append(Clause(m.group(1), m.group(2).strip(), body, path))
    return clauses


def parse_clauses_from_pdf(path: str) -> list[Clause]:
    """Découpe un contrat PDF par titres contenant 'clause' (fallback)."""
    import fitz

    doc = fitz.open(path)
    try:
        text = "\n".join(p.get_text("text") for p in doc.pages(0, 50))
    finally:
        doc.close()
    parts = re.split(r"\n(?=.*[Cc]lause\s+C-\d+)", text)
    clauses: list[Clause] = []
    for part in parts:
        m = re.search(r"[Cc]lause\s+(C-\d+)\s*[-–:]?\s*(.*)", part)
        if m:
            clauses.append(Clause(m.group(1), m.group(2).strip()[:120],
                                  part.strip(), path))
    return clauses


def load_contract_corpus(ctx: ClaimContext) -> list[Clause]:
    """Charge les clauses du contrat synthétique + tout contrat PDF joint."""
    from pathlib import Path

    from app.config import settings

    md_path = (settings.vehide_dir.parent / "synthetic-dataset"
               / "contracts" / "auto-policy-synthetic.md")
    clauses: list[Clause] = []
    if md_path.exists():
        clauses.extend(parse_clauses_from_md(str(md_path)))
    for doc in ctx.documents:
        if doc.status == "ok" and "contract" in doc.doc_id.lower():
            if doc.path.suffix.lower() == ".pdf":
                clauses.extend(parse_clauses_from_pdf(str(doc.path)))
            elif doc.path.suffix.lower() in {".md", ".txt"}:
                clauses.extend(parse_clauses_from_md(str(doc.path)))
    return clauses


def _bm25_scores(query_tokens: list[str], corpus_tokens: list[list[str]]) -> list[float]:
    from rank_bm25 import BM25Okapi

    bm25 = BM25Okapi(corpus_tokens)
    return [float(s) for s in bm25.get_scores(query_tokens)]


def _tfidf_scores(query: str, texts: list[str]) -> list[float]:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    vect = TfidfVectorizer(lowercase=True, stop_words=None)
    matrix = vect.fit_transform(texts + [query])
    sims = cosine_similarity(matrix[-1:], matrix[:-1]).flatten()
    return [float(s) for s in sims]


def incident_type_mapping() -> dict[str, str]:
    """Correspondance type de sinistre déclaré → garantie du contrat."""
    return {
        "collision": "collision_damage",
        "collision_damage": "collision_damage",
        "theft": "theft",
        "vol": "theft",
        "glass": "glass",
        "vitre": "glass",
        "mechanical_failure": "",
        "panne": "",
        "fire": "",
    }


def check_policy_validity(ctx: ClaimContext) -> dict[str, Any] | None:
    """Vérifie que la date du sinistre est dans la période de validité."""
    incident_date = None
    for e in ctx.store.evidences:
        d = e.attributes.get("incident_date")
        if d:
            incident_date = str(d)
            break
    if not incident_date or not ctx.policy.effective_from:
        return None
    try:
        d_inc = date.fromisoformat(incident_date)
        d_from = date.fromisoformat(ctx.policy.effective_from)
        d_to = date.fromisoformat(ctx.policy.effective_to) if ctx.policy.effective_to else None
    except ValueError:
        return None
    valid = d_inc >= d_from and (d_to is None or d_inc <= d_to)
    return {
        "valid": valid,
        "incident_date": incident_date,
        "effective_from": ctx.policy.effective_from,
        "effective_to": ctx.policy.effective_to or "ouvert",
        "reason": (
            f"Sinistre du {incident_date} dans la période de validité "
            f"({ctx.policy.effective_from} → {ctx.policy.effective_to or 'ouvert'})."
            if valid else
            f"Sinistre du {incident_date} HORS période de validité "
            f"({ctx.policy.effective_from} → {ctx.policy.effective_to or 'ouvert'})."
        ),
    }


def match_clauses(ctx: ClaimContext, top_k: int = 4) -> list[dict[str, Any]]:
    """Recherche hybride des clauses pertinentes pour ce dossier."""
    clauses = load_contract_corpus(ctx)
    if not clauses:
        return []
    incident = ctx.form.get("incident") or {}
    query_parts = [
        str(incident.get("type", "")),
        str(incident.get("description", "")),
        str(ctx.form.get("policy", {}).get("coverage", "")),
    ]
    if ctx.fraud_result.get("signals"):
        query_parts.append("contradiction fraude revue")
    if ctx.consistency_result.get("status") != "consistent":
        query_parts.append("preuve manquante revue humaine")
    query = " ".join(p for p in query_parts if p)

    corpus_tokens = [c.keywords for c in clauses]
    texts = [f"{c.title} {c.text}" for c in clauses]
    q_tokens = re.findall(r"[a-zà-ÿ]{3,}", query.lower())

    try:
        bm = _bm25_scores(q_tokens, corpus_tokens)
    except ZeroDivisionError:  # pragma: no cover
        bm = [0.0] * len(clauses)
    tf = _tfidf_scores(query, texts)

    # Fusion hybride normalisée (BM25 60 % / TF-IDF 40 %)
    max_bm = max(bm) or 1.0
    hybrid = [0.6 * b / max_bm + 0.4 * t for b, t in zip(bm, tf)]
    ranked = sorted(zip(clauses, hybrid), key=lambda x: -x[1])

    # Les clauses C-01 (collision) et C-05 (franchise) sont quasi toujours
    # pertinentes pour un sinistre collision couvert : boost si type collision.
    incident_type = str(incident.get("type", "")).lower()
    fraud_rules = ctx.fraud_result.get("rules", [])
    is_inconsistent = ctx.consistency_result.get("status") == "inconsistent"
    is_ambiguous = ctx.consistency_result.get("status") == "ambiguous"
    missing_evidence = ctx.consistency_result.get("missing_evidence", False)
    boosted: list[tuple[Clause, float]] = []
    for clause, score in ranked:
        if incident_type == "collision" and clause.clause_id in {"C-01", "C-05"}:
            score += 0.15
        if (fraud_rules or is_inconsistent) and clause.clause_id == "C-04":
            score += 0.30
        if not ctx.estimate_fields and clause.clause_id == "C-03":
            score += 0.25
        if (missing_evidence or is_ambiguous) and clause.clause_id == "C-03":
            score += 0.2
        boosted.append((clause, score))
    boosted.sort(key=lambda x: -x[1])

    return [
        {
            "clause_id": c.clause_id,
            "title": c.title,
            "text": c.text,
            "relevance": round(min(1.0, s), 3),
            "source": c.source,
        }
        for c, s in boosted[:top_k]
        if s > 0.05
    ]


def process_contract(ctx: ClaimContext) -> None:
    """Raisonnement contrat : validité, garantie, clauses citables."""
    started = time.perf_counter()

    # --- validité de la police ----------------------------------------
    validity = check_policy_validity(ctx)
    if validity:
        ctx.store.add_evidence(
            EvidenceItem(
                evidence_id="ev-contract-policy-validity",
                source_type="contract",
                source_ref=f"policies.json#{ctx.policy.policy_id}#periode",
                claim=validity["reason"],
                confidence=0.95 if validity["valid"] else 0.9,
                attributes={
                    "policy_valid": validity["valid"],
                    "incident_date": validity["incident_date"],
                    "effective_from": validity["effective_from"],
                    "effective_to": validity["effective_to"],
                    "clause_ids": ["C-01"],
                },
            )
        )

    # --- garantie souscrite --------------------------------------------
    mapping = incident_type_mapping()
    incident_type = str((ctx.form.get("incident") or {}).get("type", "")).lower()
    coverage_list = [str(c).lower() for c in ctx.policy.coverage]
    required_coverage = mapping.get(incident_type)
    if not required_coverage and not incident_type:
        # Formulaire sans type d'incident (ex. dossier de démonstration) :
        # la garantie attendue est celle déclarée dans le formulaire.
        form_policy = ctx.form.get("policy") or {}
        declared_cov = form_policy.get("coverage", "")
        if isinstance(declared_cov, list):
            declared_cov = declared_cov[0] if declared_cov else ""
        from app.pipeline.orchestrator import COVERAGE_ALIASES

        required_coverage = COVERAGE_ALIASES.get(str(declared_cov).lower())
    if required_coverage:
        covered = required_coverage in coverage_list
        claim_text = (
            f"La garantie « {required_coverage} » "
            + ("est souscrite par la police." if covered else
               "n'est PAS souscrite par la police "
               f"(garanties : {', '.join(ctx.policy.coverage) or 'aucune'}).")
        )
        clause_ids = ["C-01", "C-02"] if covered else ["C-02"]
    else:
        # Type de sinistre hors garanties connues (ex. panne mécanique) :
        # couvert uniquement si le type figure directement dans la police.
        covered = bool(incident_type) and incident_type in coverage_list
        claim_text = (
            f"Le type de sinistre « {incident_type or 'non précisé'} » "
            + ("figure dans les garanties souscrites." if covered else
               "ne correspond à aucune garantie souscrite "
               f"(garanties : {', '.join(ctx.policy.coverage) or 'aucune'}) : "
               "exclusion (clause C-02).")
        )
        clause_ids = ["C-01", "C-02"] if covered else ["C-02"]
    ctx.store.add_evidence(
        EvidenceItem(
            evidence_id="ev-contract-coverage",
            source_type="contract",
            source_ref=f"policies.json#{ctx.policy.policy_id}#coverage",
            claim=claim_text,
            confidence=0.95,
            attributes={
                "required_coverage": required_coverage or incident_type,
                "covered": covered,
                "policy_coverage": ctx.policy.coverage,
                "clause_ids": clause_ids,
            },
        )
    )

    # --- clauses applicables (RAG hybride) ------------------------------
    matches = match_clauses(ctx)
    ctx.clause_matches = matches
    for m in matches:
        ctx.store.add_evidence(
            EvidenceItem(
                evidence_id=f"ev-contract-clause-{m['clause_id'].lower()}",
                source_type="contract",
                source_ref=f"{m['source']}#{m['clause_id']}",
                claim=(
                    f"Clause {m['clause_id']} — {m['title']} : applicable à ce "
                    f"dossier (pertinence {m['relevance']:.2f}). Texte : {m['text']}"
                ),
                confidence=0.9,
                attributes={
                    "clause_id": m["clause_id"],
                    "clause_title": m["title"],
                    "clause_text": m["text"],
                    "relevance": m["relevance"],
                },
            )
        )

    # --- franchise -------------------------------------------------------
    if ctx.policy.deductible_eur:
        ctx.store.add_evidence(
            EvidenceItem(
                evidence_id="ev-contract-deductible",
                source_type="contract",
                source_ref=f"policies.json#{ctx.policy.policy_id}#deductible",
                claim=(
                    f"Franchise contractuelle de {ctx.policy.deductible_eur:.0f} EUR "
                    f"(police {ctx.policy.policy_id}, clause C-05)."
                ),
                confidence=0.95,
                attributes={
                    "deductible_eur": ctx.policy.deductible_eur,
                    "clause_ids": ["C-05"],
                },
            )
        )

    ctx.timing("contract_agent", (time.perf_counter() - started) * 1000)
    ctx.log("contract_analyzed", clauses=[m["clause_id"] for m in matches],
            policy_valid=validity["valid"] if validity else None)
