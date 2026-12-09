"""Run on a fresh synthetic-only service. This evaluation creates claims and one review."""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter

import httpx
from pipeline_smoke import run


def verify(client):
    pipeline = run(client)
    rows = []
    fixtures = {}

    def get(path):
        return client.get(path).raise_for_status().json()

    cases = [
        ("en", "How was compensation calculated?", "financials", "covered"),
        ("fr", "Quels justificatifs manquent ?", "missing", "missing"),
        ("ar", "لماذا ارتفع مؤشر المخاطر؟", "risk", "investigation"),
        ("fr", "Quelles clauses s’appliquent ?", "clauses", "not_covered"),
    ]
    for claim, (lang, q, topic, category) in zip(pipeline["claims"], cases):
        cid = claim["claim_id"]
        base = "/api/v1/claims/" + cid
        ids = {e["evidence_id"] for e in get(base + "/evidence")["evidences"]}
        start = perf_counter()
        reply = (
            client.post(base + "/chat", json={"question": q, "language": lang})
            .raise_for_status()
            .json()
        )
        elapsed = round((perf_counter() - start) * 1000, 1)
        letter = get(base + "/letter?language=" + lang)
        rows.append(
            {
                "claim_id": cid,
                "language": lang,
                "topic_correct": reply["topic"] == topic,
                "chat_ms": elapsed,
                "chat_mode": reply["mode"],
                "citations": len(reply["citations"]),
                "all_resolved": bool(reply["citations"])
                and set(reply["citations"]) <= ids,
                "letter_category_correct": letter["category"] == category,
                "letter_mode": letter["mode"],
            }
        )
        if not fixtures:
            fixtures = {
                "chat": {
                    "request": {"question": q, "language": lang},
                    "response": reply,
                },
                "letter": letter,
            }
    base = "/api/v1/claims/CLM-SYN-001"
    decision = get(base + "/decision")
    fixtures["queue"] = get("/api/v1/reviews/queue")
    body = {
        "action": "escalate",
        "expected_version": 1,
        "justification": "Second investigator requested for this synthetic evaluation.",
        "citations": decision["citations"],
    }
    fixtures["review"] = {
        "request": body,
        "response": client.post(base + "/review", json=body).raise_for_status().json(),
    }
    conflict = client.post(base + "/review", json=body)
    result = (
        client.post(base + "/counterfactuals", json={"deductible_eur": 500})
        .raise_for_status()
        .json()
    )
    fixtures["counterfactual"] = {
        k: v for k, v in result.items() if k != "hypothetical_evidence"
    }
    return {
        "pipeline": pipeline,
        "investigation": rows,
        "stale_review_http_status": conflict.status_code,
        "original_preserved": get(base + "/decision") == decision,
        "version_count": len(get(base + "/history")),
    }, fixtures


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--url", required=True)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--fixtures", type=Path)
    args = p.parse_args()
    with httpx.Client(
        base_url=args.url,
        headers={"Authorization": "Bearer " + os.environ["CLAIMSHIELD_EVAL_TOKEN"]},
        timeout=180,
    ) as client:
        report, fixtures = verify(client)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    if args.fixtures:
        args.fixtures.write_text(
            json.dumps(fixtures, indent=2, ensure_ascii=False) + "\n"
        )
    print(json.dumps(report["investigation"], ensure_ascii=False))
