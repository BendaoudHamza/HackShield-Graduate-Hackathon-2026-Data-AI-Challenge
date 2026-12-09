"""Exercise a fresh running API over HTTP, then score the completed decisions offline."""

import argparse
import os
import json
import mimetypes
from collections import Counter
from pathlib import Path
from statistics import mean
from time import perf_counter

import httpx

PACK = Path(__file__).resolve().parents[2] / "data/synthetic-dataset"


def run(client, fixtures=None):
    contract = PACK / "contracts/auto-policy-synthetic.md"
    indexing_calls = 0
    processing_calls = Counter(embedding_calls=0, generation_calls=0)
    for policy in json.loads((PACK / "policies.json").read_text()):
        indexed = client.post(
            "/api/v1/policies",
            data={"schedule": json.dumps(policy)},
            files={"contract": (contract.name, contract.read_bytes(), "text/markdown")},
        ).raise_for_status()
        indexing_calls += indexed.json()["embedding_calls"]
    rows = []
    agents = Counter()
    for form in json.loads((PACK / "claims.json").read_text()):
        cid = form["claim_id"]
        base = "/api/v1/claims/" + cid
        client.post("/api/v1/claims", json={"claim_id": cid}).raise_for_status()
        files = [
            ("files", ("claim.json", json.dumps(form).encode(), "application/json"))
        ]
        for name in form["attachments"]:
            path = PACK / name
            files.append(
                ("files", (path.name, path.read_bytes(), mimetypes.guess_type(name)[0]))
            )
        client.post(base + "/attachments", files=files).raise_for_status()
        start = perf_counter()
        job = client.post(base + "/process").raise_for_status().json()
        with client.stream("GET", job["events_url"]) as response:
            response.raise_for_status()
            events = [
                json.loads(line[6:])
                for line in response.iter_lines()
                if line.startswith("data: ")
            ]
        elapsed = round((perf_counter() - start) * 1000, 1)
        if events[-1]["stage"] != "completed":
            raise RuntimeError((cid, events[-1]))
        decision = client.get(base + "/decision").raise_for_status().json()
        evidence = client.get(base + "/evidence").raise_for_status().json()
        ids = {e["evidence_id"] for e in evidence["evidences"]}
        for event in events:
            for key in processing_calls:
                processing_calls[key] += event.get(key, 0)
            if "agent" in event:
                a = event["agent"]
                agents[a["source_type"] + "/" + a["status"]] += 1
        rows.append(
            dict(
                claim_id=cid,
                decision=decision["decision"],
                route=decision["route"],
                eligible_eur=decision["financials"]["eligible_amount_eur"],
                latency_ms=elapsed,
                citations=len(decision["citations"]),
                valid=sum(i in ids for i in decision["citations"]),
                clauses=decision["applicable_clauses"],
            )
        )
        if fixtures and len(rows) == 1:
            fixtures.mkdir(exist_ok=True, parents=True)
            (fixtures / "processing.json").write_text(
                json.dumps(
                    dict(process=job, events=events, decision=decision), indent=2
                )
                + "\n"
            )
    labels = {
        r["claim_id"]: r
        for r in json.loads((PACK / "expected-results.json").read_text())
    }
    correct = sum(
        (r["decision"], r["route"])
        == (labels[r["claim_id"]]["coverage_decision"], labels[r["claim_id"]]["route"])
        for r in rows
    )
    return dict(
        claims=rows,
        indexing_embedding_calls=indexing_calls,
        processing_api_usage=dict(processing_calls),
        correct=correct,
        total=len(rows),
        decision_and_route_accuracy=correct / len(rows),
        review_rate=mean(r["route"] != "automatic" for r in rows),
        citation_validity=sum(r["valid"] for r in rows)
        / sum(r["citations"] for r in rows),
        required_clauses_present=all(
            set(labels[r["claim_id"]]["required_citations"]) <= set(r["clauses"])
            for r in rows
        ),
        mean_latency_ms=round(mean(r["latency_ms"] for r in rows), 1),
        p95_latency_ms=max(r["latency_ms"] for r in rows),
        agent_status_counts=dict(agents),
        agent_failure_rate=sum(n for k, n in agents.items() if k.endswith("/failed"))
        / agents.total(),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--fixtures", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with httpx.Client(headers={"Authorization":"Bearer "+os.environ["CLAIMSHIELD_EVAL_TOKEN"]},base_url=args.url, timeout=180) as client:
        report = json.dumps(run(client, args.fixtures), indent=2)
        print(report)
        if args.output:
            args.output.write_text(report + "\n")
