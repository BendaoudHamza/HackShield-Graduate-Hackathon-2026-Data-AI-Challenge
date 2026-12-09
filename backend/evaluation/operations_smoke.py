"""Run the official pipeline, investigation, policy and fraud suites on a fresh stack."""

import argparse
import json
import os
from pathlib import Path

import httpx
from fraud_benchmark import evaluate
from investigation_smoke import verify
from policy_smoke import benchmark


def run(url):
    with httpx.Client(
        base_url=url,
        headers={"Authorization": "Bearer " + os.environ["CLAIMSHIELD_EVAL_TOKEN"]},
        timeout=180,
    ) as client:
        report, _ = verify(client)
        report["analytics"] = client.get("/api/v1/analytics").raise_for_status().json()
    report["policy"] = benchmark(url)
    report["fraud"] = evaluate(url, None, None)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(run(args.url), indent=2) + "\n")
