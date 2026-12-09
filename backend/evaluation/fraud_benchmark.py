"""Benchmark labelled synthetic review scenarios in a fresh local database."""

import argparse
import os
import json
from math import ceil
from pathlib import Path
from statistics import mean
from time import perf_counter

import httpx

ROOT = Path(__file__).resolve().parents[2]


def store_for(cid, facts):
    entries = []
    for i, (source, field, value, *metadata) in enumerate(facts):
        entries.append(
            {
                "evidence_id": f"ev-example-{i}",
                "source_type": source,
                "source_ref": f"{source}-{i}.mock",
                "claim": f"{field}: {value}",
                "confidence": 1,
                "attributes": {
                    "field": field,
                    "value": value,
                    "extraction_method": "synthetic_fixture",
                    **(metadata[0] if metadata else {}),
                },
            }
        )
    return {
        "claim_id": cid,
        "domain": "auto",
        "evidences": entries,
        "consistency": {"status": "consistent", "issues": []},
        "fraud": {"score": 0, "signals": []},
    }


def ratio(num, den):
    return round(num / den, 4) if den else None


def evaluate(url, example_dir=None, only_split=None):
    splits = json.loads((ROOT / "fixtures/fraud/scenarios.json").read_text())
    results = {}
    with httpx.Client(headers={"Authorization":"Bearer "+os.environ["CLAIMSHIELD_EVAL_TOKEN"]},base_url=url, timeout=120) as client:

        def publish(cid, facts):
            res = client.post("/v1/evidence-stores", json=store_for(cid, facts))
            res.raise_for_status()
            if res.status_code != 201:
                raise RuntimeError("Use a fresh evaluation database for cold measurements.")

        for split, scenarios in splits.items():
            if only_split and split != only_split:
                continue
            rows = []
            counts = dict(tp=0, fn=0, fp=0, tn=0)
            abstentions = 0
            for scenario in scenarios:
                cid = f"benchmark-{split}-{scenario['case']}"
                for i, prior in enumerate(scenario.get("history", [])):
                    publish(f"{cid}-prior-{i}", prior)
                publish(cid, scenario["facts"])
                endpoint = "/api/v1/claims/" + cid
                start = perf_counter()
                report = client.get(endpoint + "/fraud").raise_for_status().json()
                latency = round((perf_counter() - start) * 1000, 2)
                pred = report["band"] in {"elevated", "high"}
                label = scenario["review"]
                outcome = ("tp" if label else "fp") if pred else ("fn" if label else "tn")
                if report["score"] is None:
                    abstentions += 1
                    outcome = "abstained"
                else:
                    counts[outcome] += 1
                rows.append(
                    dict(
                        case=scenario["case"],
                        review=label,
                        band=report["band"],
                        result=outcome,
                        ms=latency,
                        semantic_status=report["semantic_status"],
                        embedding_calls=report["embedding_calls"],
                        generation_calls=report["generation_calls"],
                    )
                )
                if example_dir and scenario["case"] == "second-request":
                    example_dir.mkdir(exist_ok=True, parents=True)
                    for name, data in [
                        ("fraud", report),
                        ("graph", client.get(endpoint + "/graph").raise_for_status().json()),
                        ("evidence", store_for(cid, scenario["facts"])),
                    ]:
                        (example_dir / f"example-{name}.json").write_text(
                            json.dumps(data, indent=2, ensure_ascii=False) + "\n"
                        )
            tp, fn, fp, tn = (counts[k] for k in ("tp", "fn", "fp", "tn"))
            times = sorted(r["ms"] for r in rows)
            results[split] = dict(
                cases=len(rows),
                abstained=abstentions,
                confusion=counts,
                precision=ratio(tp, tp + fp),
                recall=ratio(tp, tp + fn),
                f1=ratio(2 * tp, 2 * tp + fp + fn),
                fpr=ratio(fp, fp + tn),
                mean_ms=round(mean(times), 2),
                p95_ms=times[ceil(0.95 * len(times)) - 1],
                embedding_calls=sum(r["embedding_calls"] for r in rows),
                generation_calls=sum(r["generation_calls"] for r in rows),
                observations=rows,
            )
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://127.0.0.1:8000")
    p.add_argument("--example-dir", type=Path)
    p.add_argument("--split", choices=["development", "held_out"])
    args = p.parse_args()
    print(json.dumps(evaluate(args.url, args.example_dir, args.split), indent=2))
