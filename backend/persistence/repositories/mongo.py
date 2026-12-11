from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pymongo import ReturnDocument

from backend.persistence.serialization import to_mongo, to_public


class OptimisticLockError(RuntimeError):
    pass


class MongoRepository:
    def __init__(self, collection, business_key: str):
        self.collection = collection
        self.business_key = business_key

    async def create(self, document: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        payload = {**document, "created_at": document.get("created_at", now), "updated_at": now, "version": document.get("version", 1)}
        result = await self.collection.insert_one(to_mongo(payload))
        stored = await self.collection.find_one({"_id": result.inserted_id})
        return to_public(stored)

    async def get(self, value: str) -> dict[str, Any] | None:
        return to_public(await self.collection.find_one({self.business_key: value}))

    async def list(self, query: dict[str, Any] | None = None, limit: int = 100) -> list[dict[str, Any]]:
        cursor = self.collection.find(query or {}).sort("updated_at", -1).limit(limit)
        return [to_public(item) async for item in cursor]

    async def update(self, value: str, changes: dict[str, Any], expected_version: int) -> dict[str, Any]:
        updated = await self.collection.find_one_and_update(
            {self.business_key: value, "version": expected_version},
            {"$set": {**to_mongo(changes), "updated_at": datetime.now(timezone.utc)}, "$inc": {"version": 1}},
            return_document=ReturnDocument.AFTER,
        )
        if updated is None:
            raise OptimisticLockError(f"concurrent update rejected for {self.business_key}={value}")
        return to_public(updated)

    async def upsert(self, value: str, document: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        updated = await self.collection.find_one_and_update(
            {self.business_key: value},
            {"$set": {**to_mongo(document), self.business_key: value, "updated_at": now}, "$setOnInsert": {"created_at": now, "version": 1}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return to_public(updated)
