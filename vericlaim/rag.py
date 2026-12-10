"""Search the synthetic auto contract locally, one Markdown clause at a time."""
from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from rank_bm25 import BM25Okapi

from vericlaim.models import Evidence, EvidenceStore

CONTRACT = Path(__file__).resolve().parents[1] / "data/synthetic-dataset/contracts/auto-policy-synthetic.md"


@dataclass(frozen=True)
class Clause:
    clause_id: str
    title: str
    body: str


def tokenize(text: str) -> list[str]:
    """Use identical rules for queries and clauses, including collision_damage."""
    return re.findall(r"[a-z0-9]+", text.lower())


@lru_cache(maxsize=1)
def build_index(markdown: str) -> tuple[list[Clause], BM25Okapi]:
    """Reuse the index while the actual contract text stays the same."""
    clauses = []
    seen = set()
    for section in re.split(r"^##\s+", markdown, flags=re.MULTILINE)[1:]:
        heading, _, body = section.partition("\n")
        match = re.fullmatch(r"Clause (C-\d+) - (.+)", heading.strip())
        if not match or not body.strip():
            raise ValueError(f"Invalid contract section: {heading}")
        clause_id, title = match.groups()
        if clause_id in seen:
            raise ValueError(f"Duplicate contract clause: {clause_id}")
        seen.add(clause_id)
        clauses.append(Clause(clause_id, title, body.strip()))
    if not clauses:
        raise ValueError("No clauses found in contract")
    documents = [tokenize(f"{clause.title} {clause.body}") for clause in clauses]
    return clauses, BM25Okapi(documents)


def search(markdown: str, query: str) -> list[tuple[Clause, float]]:
    """Return positive matches, best first. Equal scores keep the contract order."""
    clauses, index = build_index(markdown)
    scores = index.get_scores(tokenize(query))
    matches = [(clause, float(score)) for clause, score in zip(clauses, scores) if score > 0]
    return sorted(matches, key=lambda match: match[1], reverse=True)


def claim_queries(store: EvidenceStore) -> list[str]:
    """Use the contract's vocabulary for each issue raised by the evidence."""
    facts = {e.evidence_id: e.attributes for e in store.evidences}
    incident = facts.get("ev-form-incident-type", {}).get("incident_type")
    if incident == "mechanical_failure":
        return ["mechanical failure"]

    queries = []
    if incident == "collision":
        queries.append("collision damage effective dates")
    if store.fraud.signals:
        queries.append("fraud review material contradictions")
    elif store.consistency.status != "consistent":
        queries.append("missing evidence human review")
    elif "ev-policy-deductible" in facts:
        queries.append("deductible eligible repair amount")
    return queries


def retrieve(store: EvidenceStore) -> list[Evidence]:
    """Keep the best match per query and store each source clause once."""
    markdown = CONTRACT.read_text(encoding="utf-8")
    retrieved = {}
    for query in claim_queries(store):
        matches = search(markdown, query)
        if not matches:
            continue
        clause, score = matches[0]
        if clause.clause_id in retrieved:
            continue
        retrieved[clause.clause_id] = Evidence(
            evidence_id=f"ev-contract-{clause.clause_id.lower()}",
            source_type="contract",
            source_ref=f"{CONTRACT.name}#{clause.clause_id}",
            claim=clause.body,
            confidence=1.0,  # Exact text copied from the source. Relevance is scored separately.
            attributes={"clause_id": clause.clause_id, "title": clause.title,
                        "query": query, "bm25_score": round(score, 4)},
        )
    return list(retrieved.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help="English search terms, e.g. 'mechanical failure'")
    query = parser.parse_args().query
    matches = search(CONTRACT.read_text(encoding="utf-8"), query)
    for clause, score in matches:
        print(f"{clause.clause_id}  {score:.4f}  {clause.title}\n{clause.body}\n")
    if not matches:
        print("No matching clauses.")
