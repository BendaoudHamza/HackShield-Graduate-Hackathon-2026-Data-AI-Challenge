import re
from collections import Counter
from math import log1p

from langchain_core.runnables import RunnableLambda
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import provider
from ..db import ContractChunk, Policy
from ..models import Evidence, EvidenceStore, Model
from .index import vector_or_none


class Hit(Model):
    clause_id: str
    text: str
    source_ref: str
    score: float


def terms(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def keyword_scores(rows, query):
    """BM25 with document frequencies calculated within the policy."""
    docs = [Counter(terms(row.content)) for row in rows]
    avg = sum(doc.total() for doc in docs) / len(docs)
    scores = dict.fromkeys((r.clause_id for r in rows), 0.0)
    for token in set(terms(query)):
        df = sum(token in doc for doc in docs)
        idf = log1p((len(rows) - df + 0.5) / (df + 0.5))
        for row, doc in zip(rows, docs):
            tf = doc[token]
            scores[row.clause_id] += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * doc.total() / avg))
    return scores


def retrieve(db: Session, policy: Policy, query: str, k: int):
    scope = ContractChunk.contract_version == policy.contract_version
    rows = db.scalars(select(ContractChunk).where(scope).order_by(ContractChunk.clause_id)).all()
    if not rows:
        raise ValueError("policy_has_no_clauses")
    lexical = RunnableLambda(lambda q: keyword_scores(rows, q)).invoke(query)
    peak = max(lexical.values())
    scores = {cid: value / peak if peak else 0 for cid, value in lexical.items()}
    model = provider.embedding_model()
    calls = 0
    mode = "keyword"
    if model and all(row.embedding_model == model for row in rows):
        calls = 1
        query_vector = vector_or_none(model, query)
        if query_vector is not None:
            distance = ContractChunk.embedding.cosine_distance(query_vector)
            for cid, dist in db.execute(select(ContractChunk.clause_id, distance).where(scope)):
                scores[cid] = 0.5 * scores[cid] + 0.5 * max(0, min(1, 1 - dist))
            mode = "hybrid"
    ranked = sorted(rows, key=lambda r: (-scores[r.clause_id], r.clause_id))
    return [Hit(clause_id=r.clause_id, text=r.content, source_ref=r.source_ref,
                score=scores[r.clause_id]) for r in ranked[:k]], mode, calls


def contract_evidence(db: Session, policy: Policy, hit: Hit) -> Evidence:
    row = db.get(ContractChunk, (policy.contract_version, hit.clause_id))
    if row is None or row.content != hit.text or row.source_ref != hit.source_ref:
        raise ValueError("citation_invalid")
    return Evidence(evidence_id="ev-contract-" + hit.clause_id.encode().hex(), source_type="contract",
                    claim=f"Policy {policy.policy_id}, clause {hit.clause_id}.", confidence=1,
                    source_ref=hit.source_ref, attributes={"field": "policy_clause", "extraction_method": "indexed_text",
                    "value": {"clause_id": hit.clause_id, "text": hit.text, "policy_id": policy.policy_id,
                              "contract_version": policy.contract_version}})


def attach(store: EvidenceStore, additions: list[Evidence]) -> EvidenceStore:
    records = {e.evidence_id: e for e in store.evidences}
    for e in additions:
        if e.evidence_id in records and e != records[e.evidence_id]:
            raise ValueError("citation_invalid")
        records[e.evidence_id] = e
    return EvidenceStore.model_validate({**store.model_dump(), "evidences": list(records.values())})
