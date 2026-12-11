from __future__ import annotations

from pymongo import ASCENDING, DESCENDING, AsyncMongoClient, IndexModel
from pymongo.server_api import ServerApi

from backend.persistence.config import MongoSettings


COLLECTIONS = (
    "claims", "attachments", "evidence_stores", "agent_runs", "agent_events",
    "agent_results", "evidence_relations", "fraud_assessments", "decisions",
    "reviews", "letters", "audit_logs", "evaluation_metrics",
)


INDEXES: dict[str, list[IndexModel]] = {
    "claims": [IndexModel("claim_id", unique=True), IndexModel([("status", ASCENDING), ("updated_at", DESCENDING)])],
    "attachments": [
        IndexModel("attachment_id", unique=True),
        IndexModel("claim_id"),
        IndexModel("sha256"),
        IndexModel(
            [("claim_id", ASCENDING), ("filename", ASCENDING), ("sha256", ASCENDING)],
            unique=True,
            name="claim_filename_sha256_unique",
        ),
    ],
    "evidence_stores": [IndexModel("claim_id", unique=True), IndexModel("updated_at")],
    "agent_runs": [IndexModel("run_id", unique=True), IndexModel([("claim_id", ASCENDING), ("started_at", DESCENDING)]), IndexModel("status")],
    "agent_events": [IndexModel("event_id", unique=True), IndexModel([("run_id", ASCENDING), ("timestamp", ASCENDING)]), IndexModel([("claim_id", ASCENDING), ("timestamp", DESCENDING)])],
    "agent_results": [IndexModel([("run_id", ASCENDING), ("agent_name", ASCENDING), ("attempt", ASCENDING)], unique=True), IndexModel("claim_id")],
    "evidence_relations": [IndexModel("relation_id", unique=True), IndexModel("claim_id")],
    "fraud_assessments": [IndexModel([("claim_id", ASCENDING), ("version", ASCENDING)], unique=True), IndexModel("created_at")],
    "decisions": [IndexModel([("claim_id", ASCENDING), ("version", ASCENDING)], unique=True), IndexModel([("claim_id", ASCENDING), ("created_at", DESCENDING)])],
    "reviews": [IndexModel("review_id", unique=True), IndexModel([("status", ASCENDING), ("created_at", ASCENDING)]), IndexModel("claim_id")],
    "letters": [IndexModel([("claim_id", ASCENDING), ("version", ASCENDING)], unique=True)],
    # audit_id is derived from the audited action: the unique index makes every audit write idempotent
    "audit_logs": [IndexModel([("claim_id", ASCENDING), ("timestamp", DESCENDING)]), IndexModel("run_id"), IndexModel("audit_id", unique=True, name="audit_id_unique")],
    "evaluation_metrics": [IndexModel([("evaluation_id", ASCENDING), ("created_at", DESCENDING)], unique=True)],
}


class MongoDatabase:
    def __init__(self, settings: MongoSettings):
        self.settings = settings
        self.client: AsyncMongoClient | None = None
        self.db = None

    async def connect(self) -> None:
        uri = self.settings.uri()
        atlas = uri.startswith("mongodb+srv://")
        kwargs = {"serverSelectionTimeoutMS": self.settings.server_selection_timeout_ms, "retryWrites": True}
        if atlas:
            kwargs["server_api"] = ServerApi("1", strict=True, deprecation_errors=True)
        self.client = AsyncMongoClient(uri, **kwargs)
        await self.client.admin.command("ping")
        self.db = self.client[self.settings.mongodb_db]
        await self.ensure_indexes()

    async def ensure_indexes(self) -> None:
        for name in COLLECTIONS:
            collection = self.db[name]
            indexes = INDEXES.get(name, [])
            if indexes:
                await collection.create_indexes(indexes)

    async def close(self) -> None:
        if self.client is not None:
            await self.client.close()
        self.client = None
        self.db = None
