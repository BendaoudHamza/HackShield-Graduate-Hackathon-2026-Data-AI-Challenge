from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4
from pymongo import ReturnDocument

from backend.evidence.models import AgentEvent, AgentResult, DecisionResult, EvidenceRelation, EvidenceStore, FraudSignal, LetterDraft, ReviewRecord
from pymongo.errors import DuplicateKeyError
from backend.persistence.repositories import MongoRepository
from backend.persistence.repositories import OptimisticLockError
from backend.persistence.serialization import to_mongo, to_public


class PersistenceService:
    def __init__(self, db):
        self.db = db
        self.claims = MongoRepository(db.claims, "claim_id")
        self.evidence = MongoRepository(db.evidence_stores, "claim_id")
        self.reviews = MongoRepository(db.reviews, "review_id")

    async def create_claim(self, claim_id: str, domain: str, form_data: dict[str, Any]) -> dict[str, Any]:
        return await self.claims.create({"claim_id": claim_id, "domain": domain, "form_data": form_data, "status": "created", "attachment_ids": []})

    async def start_processing(self, claim_id: str, run_id: str, expected_version: int) -> dict[str, Any]:
        updated = await self.db.claims.find_one_and_update(
            {
                "claim_id": claim_id,
                "version": expected_version,
                "status": "created",
            },
            {
                "$set": {
                    "status": "processing",
                    "active_run_id": run_id,
                    "updated_at": datetime.now(timezone.utc),
                },
                "$inc": {"version": 1},
            },
            return_document=ReturnDocument.AFTER,
        )
        if updated is None:
            raise OptimisticLockError("claim is already processing or was concurrently modified")
        return to_public(updated)

    async def save_evidence_store(self, store: EvidenceStore) -> dict[str, Any]:
        return await self.evidence.upsert(store.claim_id, store.to_official_dict())

    async def save_attachment(self, claim_id: str, metadata: dict[str, Any]) -> dict[str, Any]:
        payload = {**metadata, "claim_id": claim_id, "created_at": datetime.now(timezone.utc)}
        try:
            await self.db.attachments.insert_one(to_mongo(payload))
            stored = payload
        except DuplicateKeyError:
            existing = await self.db.attachments.find_one(
                {
                    "claim_id": claim_id,
                    "filename": metadata["filename"],
                    "sha256": metadata["sha256"],
                }
            )
            if existing is None:
                raise
            stored = to_public(existing)
        await self.db.claims.update_one(
            {"claim_id": claim_id},
            {"$addToSet": {"attachment_ids": stored["attachment_id"]}, "$set": {"updated_at": datetime.now(timezone.utc)}},
        )
        return to_public(stored)

    async def list_attachments(self, claim_id: str) -> list[dict[str, Any]]:
        cursor = self.db.attachments.find({"claim_id": claim_id}).sort("created_at", 1)
        return [to_public(item) async for item in cursor]

    async def append_event(self, event: AgentEvent) -> dict[str, Any]:
        await self.db.agent_events.insert_one(to_mongo(event))
        return event.model_dump(mode="json")

    async def list_events(self, claim_id: str) -> list[dict[str, Any]]:
        cursor = self.db.agent_events.find({"claim_id": claim_id}).sort("timestamp", 1)
        return [to_public(item) async for item in cursor]

    async def list_results(self, claim_id: str) -> list[dict[str, Any]]:
        cursor = self.db.agent_results.find({"claim_id": claim_id}).sort([("run_id", 1), ("attempt", 1)])
        return [to_public(item) async for item in cursor]

    async def save_result(self, run_id: str, result: AgentResult, attempt: int = 1) -> dict[str, Any]:
        payload = {**result.model_dump(mode="python"), "run_id": run_id, "attempt": attempt, "created_at": datetime.now(timezone.utc)}
        await self.db.agent_results.insert_one(to_mongo(payload))
        return to_public(payload)

    async def save_relations(
        self, claim_id: str, run_id: str, relations: list[EvidenceRelation]
    ) -> None:
        for relation in relations:
            stored_relation = relation.model_copy(
                update={"relation_id": f"{relation.relation_id}-{run_id.removeprefix('run-')}"}
            )
            payload = {
                **stored_relation.model_dump(mode="python"),
                "claim_id": claim_id,
                "run_id": run_id,
            }
            await self.db.evidence_relations.insert_one(to_mongo(payload))

    async def list_relations(self, claim_id: str) -> list[dict[str, Any]]:
        cursor = self.db.evidence_relations.find({"claim_id": claim_id}).sort("relation_id", 1)
        return [to_public(item) async for item in cursor]

    async def get_latest_decision(self, claim_id: str) -> dict[str, Any] | None:
        return to_public(
            await self.db.decisions.find_one(
                {"claim_id": claim_id}, sort=[("version", -1)]
            )
        )

    async def save_fraud_assessment(self, claim_id: str, run_id: str, score: float | None, risk_level: str, signals: list[FraudSignal], reason: str | None = None) -> dict[str, Any]:
        latest = await self.db.fraud_assessments.find_one({"claim_id": claim_id}, sort=[("version", -1)])
        version = 1 if latest is None else latest["version"] + 1
        payload = {"claim_id": claim_id, "run_id": run_id, "version": version, "score": score, "risk_level": risk_level, "reason": reason, "signals": [item.model_dump(mode="python") for item in signals], "created_at": datetime.now(timezone.utc)}
        await self.db.fraud_assessments.insert_one(to_mongo(payload))
        return to_public(payload)

    async def get_latest_fraud_assessment(self, claim_id: str) -> dict[str, Any] | None:
        return to_public(await self.db.fraud_assessments.find_one({"claim_id": claim_id}, sort=[("version", -1)]))

    async def latest_fraud_assessments(self, claim_ids: list[str]) -> dict[str, dict[str, Any]]:
        """Latest fraud assessment per claim, in one query (review queue)."""
        if not claim_ids:
            return {}
        cursor = await self.db.fraud_assessments.aggregate([
            {"$match": {"claim_id": {"$in": sorted(set(claim_ids))}}},
            {"$sort": {"claim_id": 1, "version": -1}},
            {"$group": {"_id": "$claim_id", "doc": {"$first": "$$ROOT"}}},
        ])
        return {item["_id"]: to_public(item["doc"]) async for item in cursor}

    async def start_run(self, claim_id: str, run_id: str, mode: str = "real") -> None:
        now = datetime.now(timezone.utc)
        await self.db.agent_runs.insert_one(
            {"run_id": run_id, "claim_id": claim_id, "status": "processing", "mode": mode, "started_at": now}
        )

    async def update_run_mode(self, run_id: str, mode: str) -> None:
        await self.db.agent_runs.update_one(
            {"run_id": run_id}, {"$set": {"mode": mode}}
        )

    async def update_run_usage(self, run_id: str, *, estimated_cost_usd: float) -> None:
        await self.db.agent_runs.update_one(
            {"run_id": run_id},
            {"$set": {"estimated_cost_usd": estimated_cost_usd}},
        )

    async def finish_run(self, run_id: str, status: str) -> None:
        await self.db.agent_runs.update_one(
            {"run_id": run_id},
            {"$set": {"status": status, "finished_at": datetime.now(timezone.utc)}},
        )

    async def append_decision(self, decision: DecisionResult, run_id: str | None = None) -> dict[str, Any]:
        for _ in range(3):
            latest = await self.db.decisions.find_one({"claim_id": decision.claim_id}, sort=[("version", -1)])
            version = 1 if latest is None else latest["version"] + 1
            payload = {**decision.model_dump(mode="python"), "version": version, "run_id": run_id, "created_at": datetime.now(timezone.utc)}
            try:
                await self.db.decisions.insert_one(to_mongo(payload))
                return to_public(payload)
            except DuplicateKeyError:
                continue
        raise OptimisticLockError("concurrent decision version allocation failed")

    async def save_letter(self, letter: LetterDraft, run_id: str | None = None) -> dict[str, Any]:
        latest = await self.db.letters.find_one({"claim_id": letter.claim_id}, sort=[("version", -1)])
        version = 1 if latest is None else latest["version"] + 1
        payload = {**letter.model_dump(mode="python"), "version": version, "run_id": run_id, "created_at": datetime.now(timezone.utc)}
        await self.db.letters.insert_one(to_mongo(payload))
        return to_public(payload)

    async def get_latest_letter(self, claim_id: str) -> dict[str, Any] | None:
        return to_public(await self.db.letters.find_one({"claim_id": claim_id}, sort=[("version", -1)]))

    async def ensure_pending_review(
        self,
        claim_id: str,
        route: str,
        reason: str,
        requested_documents: list[str] | None = None,
        *,
        request_fingerprint: str | None = None,
        origin_review_id: str | None = None,
    ) -> dict[str, Any]:
        existing = await self.db.reviews.find_one({"claim_id": claim_id, "status": "pending"})
        if existing is not None:
            return to_public(existing)
        now = datetime.now(timezone.utc)
        # uuid suffix: two queue entries for one claim within the same second must not collide
        payload = {"review_id": f"rev-queue-{claim_id.lower()}-{int(now.timestamp())}-{uuid4().hex[:8]}", "claim_id": claim_id, "route": route, "reason": reason, "requested_documents": requested_documents or [], "status": "pending", "created_at": now, "updated_at": now, "version": 1}
        if request_fingerprint:
            # remembers which document request produced this queue entry (idempotent replay)
            payload.update(request_fingerprint=request_fingerprint, origin_review_id=origin_review_id)
        await self.db.reviews.insert_one(to_mongo(payload))
        return to_public(payload)

    async def acquire_pending_review(self, claim_id: str, lock_id: str, request_fingerprint: str | None = None) -> dict[str, Any] | None:
        """Atomically move the claim's pending review to ``in_progress``.

        Exactly one concurrent caller gets the document; every other caller
        (double click, parallel request, claim without pending review) gets
        ``None`` and must not write anything.
        """
        now = datetime.now(timezone.utc)
        query: dict[str, Any] = {"claim_id": claim_id, "status": "pending"}
        if request_fingerprint:
            # never lock a queue entry produced by an identical document request:
            # the caller must replay that request's record instead (idempotency)
            query["request_fingerprint"] = {"$ne": request_fingerprint}
        locked = await self.db.reviews.find_one_and_update(
            query,
            {"$set": {"status": "in_progress", "locked_by": lock_id, "locked_fingerprint": request_fingerprint, "updated_at": now}},
            sort=[("created_at", 1)],
            return_document=ReturnDocument.AFTER,
        )
        return to_public(locked)

    async def find_document_request_replay(self, claim_id: str, request_fingerprint: str) -> dict[str, Any] | None:
        """The completed record of an identical document request still awaiting its documents."""
        queued = await self.db.reviews.find_one({"claim_id": claim_id, "status": "pending", "request_fingerprint": request_fingerprint})
        if queued is None or not queued.get("origin_review_id"):
            return None
        return to_public(await self.db.reviews.find_one({"review_id": queued["origin_review_id"], "status": "completed"}))

    async def identical_request_in_flight(self, claim_id: str, request_fingerprint: str) -> bool:
        return await self.db.reviews.count_documents({"claim_id": claim_id, "status": "in_progress", "locked_fingerprint": request_fingerprint}, limit=1) > 0

    async def record_audit(self, audit_id: str, action: str, actor: str, claim_id: str | None, details: dict[str, Any] | None = None) -> bool:
        """Append one audit entry. ``audit_id`` is derived from the action, so a
        replayed or duplicated call never creates a second entry (unique index).
        Returns False when the entry already existed. Never store secrets here."""
        payload = {"audit_id": audit_id, "action": action, "actor": actor, "claim_id": claim_id, "details": details or {}, "timestamp": datetime.now(timezone.utc)}
        try:
            await self.db.audit_logs.insert_one(to_mongo(payload))
            return True
        except DuplicateKeyError:
            return False

    async def list_audit(self, claim_id: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        query = {"claim_id": claim_id} if claim_id else {}
        cursor = self.db.audit_logs.find(query).sort("timestamp", -1).limit(limit)
        return [to_public(item) async for item in cursor]

    async def release_pending_review(self, claim_id: str, lock_id: str) -> None:
        """Put back in the queue a review whose processing failed midway."""
        await self.db.reviews.update_one(
            {"claim_id": claim_id, "status": "in_progress", "locked_by": lock_id},
            {"$set": {"status": "pending", "updated_at": datetime.now(timezone.utc)}, "$unset": {"locked_by": ""}},
        )

    async def resolve_review(self, review_id: str) -> None:
        await self.db.reviews.update_one({"review_id": review_id}, {"$set": {"status": "resolved", "updated_at": datetime.now(timezone.utc)}, "$unset": {"locked_by": ""}})

    async def resolve_pending_reviews(self, claim_id: str) -> None:
        await self.db.reviews.update_many({"claim_id": claim_id, "status": {"$in": ["pending", "in_progress"]}}, {"$set": {"status": "resolved", "updated_at": datetime.now(timezone.utc)}})

    async def queue_review(self, record: ReviewRecord) -> dict[str, Any]:
        payload = {**record.model_dump(mode="python"), "status": "pending"}
        return await self.reviews.create(payload)

    async def complete_review(self, review_id: str, expected_version: int) -> dict[str, Any]:
        return await self.reviews.update(review_id, {"status": "completed", "completed_at": datetime.now(timezone.utc)}, expected_version)

    async def record_completed_review(self, record: ReviewRecord) -> dict[str, Any]:
        payload = {**record.model_dump(mode="python"), "status": "completed", "completed_at": datetime.now(timezone.utc)}
        return await self.reviews.create(payload)
