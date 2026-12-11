"""Contract reasoner: retrieves the clause answering each contractual question ("need") for this claim and
writes it into the EvidenceStore as ``ev-contract-c-XX``.

Queries are built from the claim's evidence (incident type), not from the expected answer. Downstream rules
cite whichever clause was retrieved for a need, so retrieval errors surface as missing / wrong citations that
the citation validator and the evaluation can detect.
"""

from __future__ import annotations

import re

from vericlaim.models import Evidence, EvidenceStore, StageResult
from vericlaim.specialists.base import AGENT_VERSION, SpecialistOutput
from vericlaim.textnorm import words

from .index import Clause, ContractIndex

AGENT = f"contract_reasoner@{AGENT_VERSION}"
NEEDS = ("coverage", "exclusion", "evidence", "fraud", "deductible")


def build_queries(incident_type: str) -> dict[str, str]:
    t = incident_type.replace("_", " ")
    return {
        "coverage": f"{t} damage covered incident between policy effective dates damage consistent declared event",
        "exclusion": f"{t} excluded from coverage",
        "evidence": "claimant must provide description incident reasonable evidence damage missing evidence",
        "fraud": "material contradictions declared date damage description repair estimate history fraud review",
        "deductible": "deductible subtracted eligible repair amount covered claim accepted",
    }


def exclusion_applies(clause: Clause, incident_type: str) -> tuple[bool, str | None]:
    """Negation-aware match: the incident type must be the head of the excluded subject.

    'Mechanical failure without an insured collision is excluded ...' -> subject head 'mechanical failure';
    it excludes mechanical failures, NOT collisions (the word 'collision' is inside the 'without' qualifier).
    """
    type_words = set(words(incident_type.replace("_", " ")))
    for sentence in re.split(r"(?<=[.;])\s+", clause.text):
        m = re.search(r"^(.*?)\s+(?:is|are)\s+(?:excluded|not covered)", sentence, re.I)
        if not m:
            continue
        subject = m.group(1)
        head = re.split(r"\b(?:without|except|unless|other than|sauf|hors)\b", subject, maxsplit=1, flags=re.I)[0]
        if type_words and type_words <= set(words(head)):
            return True, subject.strip()
    return False, None


def run_reasoner(store: EvidenceStore, index: ContractIndex) -> SpecialistOutput:
    type_ev = store.get("ev-form-incident-type")
    incident_type = str(type_ev.attributes["incident_type"]) if type_ev else "unknown"
    queries = build_queries(incident_type)

    by_clause: dict[str, dict] = {}
    unanswered = []
    for need in NEEDS:
        hits = index.retrieve(queries[need], k=1)
        if not hits:
            unanswered.append(need)
            continue
        hit = hits[0]
        entry = by_clause.setdefault(hit.clause.clause_id, {"clause": hit.clause, "needs": [], "queries": {},
                                                            "scores": {}})
        entry["needs"].append(need)
        entry["queries"][need] = queries[need]
        entry["scores"][need] = round(hit.score, 3)

    evs = []
    for cid, entry in sorted(by_clause.items()):
        clause: Clause = entry["clause"]
        attrs = {"clause_id": cid, "title": clause.title, "text": clause.text, "text_sha256": clause.sha256,
                 "contract": index.name, "needs": entry["needs"], "queries": entry["queries"],
                 "bm25_scores": entry["scores"]}
        if "exclusion" in entry["needs"]:
            applies, subject = exclusion_applies(clause, incident_type)
            attrs.update({"exclusion_applies": applies, "excluded_subject": subject, "incident_type": incident_type})
        evs.append(Evidence(
            evidence_id=f"ev-contract-{cid.lower()}", source_type="contract", source_ref=f"{index.name}#{cid}",
            claim=f"Clause {cid} ({clause.title}): {clause.text}", confidence=0.95, attributes=attrs,
            produced_by=AGENT, method="retrieval"))
    stage = (StageResult(stage="contract_reasoner", status="degraded", error_state="needs_human_review",
                         message=f"no clause retrieved for: {', '.join(unanswered)}")
             if unanswered else
             StageResult(stage="contract_reasoner", status="ok",
                         message=f"retrieved {', '.join(sorted(by_clause))} for {len(NEEDS)} needs"))
    return SpecialistOutput(stage, evs)
