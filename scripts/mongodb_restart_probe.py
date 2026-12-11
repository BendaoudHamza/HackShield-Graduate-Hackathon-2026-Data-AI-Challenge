"""Write, verify or clean a MongoDB persistence probe around a container restart."""

from __future__ import annotations

import argparse
import asyncio

from pymongo import AsyncMongoClient


async def run(action: str) -> None:
    client = AsyncMongoClient("mongodb://localhost:27017", serverSelectionTimeoutMS=3000)
    collection = client.deepvision_restart_probe.probes
    try:
        if action == "write":
            await collection.replace_one({"probe_id": "restart-001"}, {"probe_id": "restart-001", "value": "persisted"}, upsert=True)
        elif action == "verify":
            document = await collection.find_one({"probe_id": "restart-001"})
            if document is None or document.get("value") != "persisted":
                raise RuntimeError("MongoDB restart probe was not persisted")
            print("restart persistence verified")
        elif action == "clean":
            await client.drop_database("deepvision_restart_probe")
    finally:
        await client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["write", "verify", "clean"])
    asyncio.run(run(parser.parse_args().action))
