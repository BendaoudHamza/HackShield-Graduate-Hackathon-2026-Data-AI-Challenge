from hashlib import sha256
import logging

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .. import provider
from ..db import ContractChunk, Policy
from .documents import Schedule, parse_contract

log = logging.getLogger(__name__)


def vector_or_none(model: str, text: str):
    try:
        return provider.embed_text(model, text)
    except Exception as exc:
        # Provider exceptions may contain request contents or credential-bearing URLs.
        log.warning("Policy embedding unavailable (%s)", type(exc).__name__)
        return None


def ingest(db: Session, schedule: Schedule, filename: str, raw: bytes):
    clauses, digest = parse_contract(filename, raw)
    metadata = schedule.model_dump(mode="json")
    identity = sha256(filename.encode() + b"\0" + raw).hexdigest()
    # Serialize concurrent indexers of identical source bytes, even across schedules.
    lock_id = int.from_bytes(bytes.fromhex(identity[:16]), signed=True, byteorder="big")
    db.execute(select(func.pg_advisory_xact_lock(lock_id)))
    stmt = insert(Policy).values(policy_id=schedule.policy_id, schedule=metadata,
                                 contract_version=identity, source_name=filename, rule_digest=digest)
    created = db.scalar(stmt.on_conflict_do_nothing().returning(Policy.policy_id))
    policy = db.scalar(select(Policy).where(Policy.policy_id == schedule.policy_id).with_for_update())
    if policy.contract_version != identity or policy.schedule != metadata or policy.source_name != filename:
        raise FileExistsError("policy_version_conflict")
    rows = list(db.scalars(select(ContractChunk).where(ContractChunk.contract_version == identity)
                           .order_by(ContractChunk.clause_id)))
    if not rows:
        rows = [ContractChunk(contract_version=identity, clause_id=c.clause_id, content=c.text,
                              source_ref=c.source_ref) for c in clauses]
        db.add_all(rows)
    model = provider.embedding_model()
    calls = 0
    for row in rows:
        if model and row.embedding_model != model:
            calls += 1
            vector = vector_or_none(model, row.content)
            if vector is None:
                break
            row.embedding = vector
            row.embedding_model = model
    indexed = sum(bool(model and r.embedding_model == model) for r in rows)
    db.commit()
    return {"policy_id": schedule.policy_id, "created": bool(created), "clauses": len(rows),
            "embedded": indexed, "embedding_calls": calls}
