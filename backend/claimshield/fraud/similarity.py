"""Nearest previous published narratives are contextual graph leads with zero risk weight."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from .. import provider
from ..db import NarrativeVector, Snapshot
from ..policy.index import vector_or_none
from .history import Link
from .rules import facts


def narrative_links(db, store, order, threshold):
    model = provider.embedding_model()
    entries = list(facts(store, {"incident_description"}, {"form"}))
    if not model or order is None or len(entries) != 1:
        return [], 0, "not_available"
    item, description = entries[0]
    if not isinstance(description, str) or not description.strip():
        return [], 0, "not_available"
    record = db.get(NarrativeVector, (store.claim_id, item.evidence_id, model))
    now = datetime.now(timezone.utc)
    calls = 0
    if record is None:
        record = NarrativeVector(claim_id=store.claim_id, evidence_id=item.evidence_id, model=model)
        db.add(record)
    if record.embedding is None and (
        record.attempted_at is None or now - record.attempted_at >= timedelta(minutes=2)
    ):
        calls = 1
        record.embedding = vector_or_none(model, description[:1500])
        record.attempted_at = now
        db.flush()
    if record.embedding is None:
        return [], calls, "provider_error"
    distance = NarrativeVector.embedding.cosine_distance(record.embedding)
    rows = db.execute(
        select(NarrativeVector.claim_id, NarrativeVector.evidence_id, distance)
        .join(Snapshot)
        .where(
            Snapshot.publication_order < order,
            NarrativeVector.model == model,
            NarrativeVector.embedding.is_not(None),
            distance <= 1 - threshold,
        )
        .order_by(distance, NarrativeVector.claim_id)
        .limit(3)
    )
    links = [
        Link(
            claim_id=cid,
            kind="narrative_similarity",
            current_id=item.evidence_id,
            prior_id=eid,
            similarity=round(min(1.0, 1 - dist), 4),
        )
        for cid, eid, dist in rows
    ]
    return links, calls, "complete"
