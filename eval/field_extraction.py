"""Field extraction exact match (docs/PLAN.md section 6.3), per field and per document kind.

Compares each label's ``expected_fields`` with what the pipeline wrote to ``<outputs>/<claim_id>/evidence_store.json``:

    incident_date     form evidence ``ev-form-incident-date``
    quote_amount_eur  first repair quote, ``ev-quote-amount`` (``amount_eur``), compared to the cent
    quote_date        first repair quote, ``ev-quote-date`` (``document_date``)

A field the pipeline did not extract counts as a miss. The document kind is the quote attachment's detected type
(``text``, ``pdf_text``, ``pdf_scanned``), with ``(unreadable)`` appended when the file could not be read; the form
fields have kind ``form``.

    python -m eval.field_extraction --labels eval/splits/dev/labels.json --outputs results/eval/dev
    python -m eval.field_extraction --labels eval/public4_fields.json --outputs results/eval/public4

Writes ``<outputs>/field_extraction.json`` unless ``--out`` is given. Report only: nothing here feeds the pipeline.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

QUOTE_FIELDS = {"quote_amount_eur": ("ev-quote-amount", "amount_eur"), "quote_date": ("ev-quote-date", "document_date")}


def _evidences(outputs: Path, claim_id: str) -> dict[str, dict] | None:
    path = outputs / claim_id / "evidence_store.json"
    if not path.is_file():
        return None
    return {e["evidence_id"]: e for e in json.loads(path.read_text(encoding="utf-8"))["evidences"]}


def quote_kind(evs: dict[str, dict]) -> str:
    """Detected type of the first quote's attachment, or 'none' when the pipeline saw no quote."""
    att_id = next((e["attributes"].get("attachment_id") for k, e in evs.items()
                   if k.startswith("ev-quote-") and e["attributes"].get("attachment_id")), None)
    atts = evs.get("ev-form-attachments", {}).get("attributes", {}).get("attachments", [])
    att = next((a for a in atts if a.get("attachment_id") == att_id), None)
    if att is None:
        return "none"
    kind = att.get("detected_type", "unknown")
    return kind if att.get("readable", False) else f"{kind} (unreadable)"


def predicted(evs: dict[str, dict], name: str):
    if name == "incident_date":
        return evs.get("ev-form-incident-date", {}).get("attributes", {}).get("incident_date")
    if name in QUOTE_FIELDS:
        ev_id, attr = QUOTE_FIELDS[name]
        return evs.get(ev_id, {}).get("attributes", {}).get(attr)
    return None  # field not produced by this pipeline version


def same(name: str, expected, got) -> bool:
    if got is None:
        return False
    if name.endswith("_eur"):
        return round(float(expected), 2) == round(float(got), 2)
    return str(expected) == str(got)


def compute(labels: list[dict], outputs: Path) -> dict:
    rows = []
    for lab in labels:
        fields = lab.get("expected_fields") or {}
        if not fields:
            continue
        evs = _evidences(outputs, lab["claim_id"]) or {}
        qkind = quote_kind(evs)
        for name, exp in fields.items():
            got = predicted(evs, name)
            rows.append({"claim_id": lab["claim_id"], "field": name,
                         "kind": "form" if name == "incident_date" else qkind,
                         "perturbation": lab.get("perturbation"), "expected": exp, "predicted": got,
                         "match": same(name, exp, got)})

    def rate(group: list[dict]) -> dict:
        n = len(group)
        ok = sum(r["match"] for r in group)
        return {"n": n, "exact": ok, "exact_match": round(ok / n, 4) if n else None}

    by_field, by_kind, by_both, by_pert = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
    for r in rows:
        by_field[r["field"]].append(r)
        by_kind[r["kind"]].append(r)
        by_both[f"{r['kind']}|{r['field']}"].append(r)
        if r["field"] != "incident_date":  # the form field does not depend on the document perturbation
            by_pert[f"{r['perturbation'] or 'none'}|{r['field']}"].append(r)
    return {
        "overall": rate(rows),
        "by_field": {k: rate(v) for k, v in sorted(by_field.items())},
        "by_kind": {k: rate(v) for k, v in sorted(by_kind.items())},
        "by_kind_and_field": {k: rate(v) for k, v in sorted(by_both.items())},
        "by_perturbation_quote_fields": {k: rate(v) for k, v in sorted(by_pert.items())},
        "misses": [r for r in rows if not r["match"]],
        "n_cases_with_fields": len({r["claim_id"] for r in rows}),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Field extraction exact match per field and per document kind.")
    ap.add_argument("--labels", type=Path, required=True, help="labels.json (or eval/public4_fields.json)")
    ap.add_argument("--outputs", type=Path, required=True, help="run_eval output folder (one folder per claim)")
    ap.add_argument("--out", type=Path, help="default: <outputs>/field_extraction.json")
    args = ap.parse_args(argv)
    labels = json.loads(args.labels.read_text(encoding="utf-8"))
    m = compute(labels, args.outputs)
    out = args.out or args.outputs / "field_extraction.json"
    out.write_text(json.dumps(m, indent=2, ensure_ascii=False), encoding="utf-8")
    o = m["overall"]
    print(f"{o['exact']}/{o['n']} fields exact ({m['n_cases_with_fields']} cases) -> {out}")
    for k, v in m["by_kind_and_field"].items():
        print(f"  {k:40s} {v['exact']}/{v['n']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
