"""Two new synthetic variations, evaluated with the frozen local rules."""

import json

from evaluate_workflow import (
    AUDIT, DATA, DATASET, ROOT, Settings, TestClient, app, get_settings, load_claims, run,
)


def main():
    claims = load_claims(DATASET / "claims.json")
    expected = json.loads((DATASET / "expected-results.json").read_text(encoding="utf-8"))
    # Freeze the expected routes before execution. Each variant uses the original devis.
    variants = [(0, "2026-11-16", 1850), (2, "2026-11-27", 8500)]
    results = []
    settings = Settings(data_dir=DATA, groq_api_key="")
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app) as client:
            for index, date, amount in variants:
                raw = claims[index]
                raw["claim_id"] = f"CLM-VAR-{index + 1:03}"
                raw["incident"]["date"] = date
                raw["estimated_amount_eur"] = amount
                result = run(client, raw, DATASET, "variant-input#/incident",
                             expected[index], AUDIT[index])
                results.append({"input": raw, "result": result})
    finally:
        app.dependency_overrides.pop(get_settings, None)
    path = ROOT / "results" / "evaluation-variants.json"
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    if not all(all(row["result"]["checks"].values()) for row in results):
        raise SystemExit("A variant differed from its expected outcome.")


if __name__ == "__main__":
    main()
