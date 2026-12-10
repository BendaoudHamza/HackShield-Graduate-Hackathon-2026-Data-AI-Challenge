"""Readable demo following SUBMISSION.md: incoming claim -> specialists -> EvidenceStore -> decision -> degraded case.

Usage: python -m vericlaim.demo                       # normal, suspicious and degraded case (dev split)
       python -m vericlaim.demo --split test-split CLM-TST-011 [...]
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
from pathlib import Path

from vericlaim.models import EvidenceStore
from vericlaim.orchestrator import process_claim

DATA = Path(__file__).resolve().parent.parent / "data"
AGENT = {"form": "Form agent", "contract": "Form agent (policy)", "pdf": "Estimate agent", "image": "Image agent"}


def _load(split: str, cid: str) -> tuple[dict, dict]:
    base = DATA / split
    claim = next(c for c in json.loads((base / "claims.json").read_text()) if c["claim_id"] == cid)
    policy = next(p for p in json.loads((base / "policies.json").read_text()) if p["policy_id"] == claim["policy_id"])
    return claim, policy


async def show(title: str, claim: dict, policy: dict, base: Path) -> None:
    inc = claim["incident"]
    print(f"\n{'=' * 100}\n{title}\n{'=' * 100}")
    print(f"1. Incoming claim {claim['claim_id']}: {inc['type']} on {inc['date']}, "
          f"{claim['estimated_amount_eur']} EUR declared, policy {policy['policy_id']}")
    print(f"   Description: {inc.get('description') or '(empty)'}")
    print(f"   Attachments: {', '.join(claim['attachments']) or '(none)'}")

    r = await process_claim(claim, policy, base)
    store = EvidenceStore.model_validate(r.evidence_store)
    print("\n2. Specialist outputs")
    for source, name in AGENT.items():
        for e in (e for e in store.evidences if e.source_type == source):
            if "bm25_score" in e.attributes:
                print(f"   [BM25] {e.attributes['query']} -> {e.attributes['clause_id']} "
                      f"({e.attributes['bm25_score']:.4f}) {e.attributes['title']}: {e.claim}")
            else:
                print(f"   [{name}] {e.evidence_id} ({e.confidence:.2f}): {e.claim}")
    for err in r.errors:
        print(f"   [error] {err}")

    score = f"{store.fraud.score:.2f}" if store.fraud.assessed else "unscored"
    print(f"\n3. EvidenceStore: {len(store.evidences)} evidences, consistency = {store.consistency.status}, "
          f"fraud risk = {store.fraud.risk}, score = {score}")
    for note in store.fraud.notes:
        print(f"   - {note}")
    for issue in store.consistency.issues:
        print(f"   - {issue}")

    d = r.decision
    amount = f", eligible {d.eligible_amount_eur:g} EUR" if d.eligible_amount_eur is not None else ""
    print(f"\n4. Decision: {d.decision.upper()} -> route {d.route}{amount} "
          f"(confidence {d.confidence}, status {r.status})")
    print(f"   Citations: {', '.join(d.citations) or '(none)'}")
    print(f"   Explanation: {d.explanation}")
    print("\n5. Draft letter")
    print(r.letter or "Draft withheld pending human review.")


async def main(split: str, ids: list[str]) -> None:
    base = DATA / split
    if ids:
        for cid in ids:
            await show(cid, *_load(split, cid), base)
        return
    await show("Normal case: covered collision", *_load(split, "CLM-SYN-001"), base)
    await show("Suspicious case: contradictions", *_load(split, "CLM-SYN-003"), base)
    claim, policy = _load(split, "CLM-SYN-001")
    broken = copy.deepcopy(claim)
    broken["attachments"] = ["../sample-claim/damage-left-side.svg", "../sample-claim/deleted-estimate.txt"]
    await show("Degraded case: CLM-SYN-001 with its repair estimate deleted", broken, policy, base)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--split", default="synthetic-dataset", choices=["synthetic-dataset", "test-split"])
    ap.add_argument("claim_ids", nargs="*")
    args = ap.parse_args()
    asyncio.run(main(args.split, args.claim_ids))
