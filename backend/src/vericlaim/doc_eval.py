"""Measure the document model: run it on test documents whose answers are known, and score every field.

    uv run vericlaim-eval-documents            # all test documents (about 10 s each on the RTX 4050)
    uv run vericlaim-eval-documents --only scan

Each field gets one of four results:
    correct   the value matches the truth
    wrong     a value was returned, but not the right one
    missed    the truth has a value, the model returned null
    invented  the truth is null (not in the document), the model returned a value  <- the worst kind of error

The documents, the truth and a report are written to data/test-documents/generated/ (ignored by git).
"""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from typing import Any

from vericlaim.config import Settings, get_settings
from vericlaim.doc_testset import TestCase, build_cases, write_cases
from vericlaim.documents import Extraction, ModelClient, OllamaClient, extract_document, pdf_text
from vericlaim.intake import read_totals

EXACT = ("document_type", "document_date", "incident_date", "currency")
MONEY = ("total_excl_tax", "vat", "total_incl_tax")
FUZZY = ("issuer", "vehicle_make_model", "location", "damage_zone")  # same words, in any spelling of accents


def _norm(value: Any) -> str:
    """Lower case, no accents, only letters and digits separated by single spaces."""
    text = unicodedata.normalize("NFKD", str(value))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return " ".join(re.findall(r"[a-z0-9]+", text))


def _compact(value: Any) -> str:
    """Letters and digits only: 'AB-123-CD' and 'ab 123 cd' are the same plate or reference."""
    return _norm(value).replace(" ", "")


def _fuzzy_match(truth: str, value: str) -> bool:
    """True when every word of one text is in the other ('Casablanca' matches 'Casablanca - Maroc (fictif)')."""
    a, b = set(_norm(truth).split()), set(_norm(value).split())
    return bool(a) and (a <= b or b <= a)


def _outcome(truth: Any, value: Any, same: bool) -> str:
    """correct / wrong / missed / invented, from the truth, the value and whether they match."""
    empty = value is None or value == [] or value == ""
    if truth is None:
        return "correct" if empty else "invented"
    if empty:
        return "missed"
    return "correct" if same else "wrong"


def score_case(truth: dict[str, Any], result: Extraction) -> dict[str, dict[str, Any]]:
    """Compare one extraction with its truth, field by field. Only the fields present in the truth are scored."""
    f = result.fields.model_dump(mode="json")
    scores: dict[str, dict[str, Any]] = {}
    for name, expected in truth.items():
        if name.startswith("_"):
            continue
        if name == "plates":
            got = sorted(_compact(p) for p in (f["vehicle_plate"], f["third_party_plate"]) if p)
            same = got == sorted(_compact(p) for p in expected)
            scores[name] = {"truth": expected, "value": [f["vehicle_plate"], f["third_party_plate"]],
                            "outcome": _outcome(expected, got, same)}
            continue
        if name == "line_items_count":
            value = len(f["line_items"])
            scores[name] = {"truth": expected, "value": value, "outcome": _outcome(expected, value or None,
                                                                                   value == expected)}
            continue
        value = f.get(name)
        if name in MONEY:
            same = value is not None and expected is not None and abs(float(value) - float(expected)) <= 0.01
        elif name in ("reference", "vehicle_plate"):
            same = value is not None and expected is not None and _compact(value) == _compact(expected)
        elif name in FUZZY:
            same = value is not None and expected is not None and _fuzzy_match(expected, value)
        elif name == "damaged_parts":
            found = [t for t in expected if any(_fuzzy_match(t, v) for v in value)]
            same = len(found) == len(expected)
            scores[name] = {"truth": expected, "value": value, "outcome": _outcome(expected, value, same),
                            "recall": f"{len(found)}/{len(expected)}"}
            continue
        else:
            same = value is not None and _norm(value) == _norm(expected)
        scores[name] = {"truth": expected, "value": value, "outcome": _outcome(expected, value, same)}
    return scores


def rules_total(case: TestCase) -> float | None:
    """What the rules reader (no model) finds as total for the same document, for comparison."""
    if case.detected_type == "text":
        text = case.content.decode("utf-8-sig", errors="replace")
    elif case.detected_type == "pdf":
        text = pdf_text(case.content)
    else:
        return None
    return read_totals(text)[0]


UNLOAD_EVERY = 8  # documents between two unloads of the model


def evaluate(cases: list[TestCase], client: ModelClient, settings: Settings) -> list[dict[str, Any]]:
    """Run the model on every case and score it. Returns one report entry per case."""
    report = []
    for number, case in enumerate(cases, start=1):
        if number % UNLOAD_EVERY == 0 and hasattr(client, "unload"):
            client.unload()  # keep the model server's memory small on a laptop (see OllamaClient.unload)
        result = extract_document(case.file_name, case.detected_type, case.content, client, settings)
        scores = score_case(case.truth, result) if result.status == "ok" else {}
        report.append({
            "case": case.name, "note": case.note, "tags": case.tags, "status": result.status, "error": result.error,
            "seconds": result.seconds, "pages": result.pages, "confidence": result.confidence,
            "rules_agree": result.rules_agree, "rules_total": rules_total(case),
            "failed_checks": [c.name for c in result.checks if c.ok is False],
            "scores": scores, "fields": result.fields.model_dump(mode="json"),
        })
    if hasattr(client, "unload"):
        client.unload()
    return report


def summary(report: list[dict[str, Any]]) -> dict[str, Any]:
    """Totals over the whole report: results per outcome, per field, and the time per document."""
    outcomes = {"correct": 0, "wrong": 0, "missed": 0, "invented": 0}
    per_field: dict[str, dict[str, int]] = {}
    for entry in report:
        for name, s in entry["scores"].items():
            outcomes[s["outcome"]] += 1
            per_field.setdefault(name, {"correct": 0, "total": 0})
            per_field[name]["total"] += 1
            per_field[name]["correct"] += s["outcome"] == "correct"
    seconds = [e["seconds"] for e in report if e["status"] == "ok"]
    return {"outcomes": outcomes, "fields_scored": sum(outcomes.values()), "per_field": per_field,
            "documents": len(report), "failed_documents": sum(e["status"] != "ok" for e in report),
            "average_seconds": round(sum(seconds) / len(seconds), 1) if seconds else None}


def print_report(report: list[dict[str, Any]]) -> None:
    """Print one line per document, every field that was not correct, then the totals."""
    print(f"{'document':<30} {'ok':>6} {'time':>7} {'conf':>5} {'rules':>6}  not correct")
    for e in report:
        if e["status"] != "ok":
            print(f"{e['case']:<30} FAILED: {e['error']}")
            continue
        bad = {n: s for n, s in e["scores"].items() if s["outcome"] != "correct"}
        good = len(e["scores"]) - len(bad)
        rules = {True: "agree", False: "DIFFER", None: "-"}[e["rules_agree"]]
        print(f"{e['case']:<30} {good:>2}/{len(e['scores']):<3} {e['seconds']:>6.1f}s {e['confidence']:>5} {rules:>6}  "
              + ("; ".join(f"{n} {s['outcome']} (truth {s['truth']!r}, got {s['value']!r})" for n, s in bad.items())
                 or "-")
              + (f"  [checks failed: {', '.join(e['failed_checks'])}]" if e["failed_checks"] else ""))
    s = summary(report)
    o = s["outcomes"]
    print(f"\nfields: {o['correct']}/{s['fields_scored']} correct, {o['wrong']} wrong, {o['missed']} missed, "
          f"{o['invented']} invented | documents failed: {s['failed_documents']}/{s['documents']} | "
          f"average {s['average_seconds']}s per document")
    print("per field: " + ", ".join(f"{n} {v['correct']}/{v['total']}" for n, v in sorted(s["per_field"].items())))


def main(argv: list[str] | None = None) -> int:
    """The `vericlaim-eval-documents` command."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", help="only the cases whose name contains this text")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args(argv)
    settings = get_settings()
    cases = [c for c in build_cases(args.seed) if not args.only or args.only in c.name]
    folder = settings.repo_root / "data" / "test-documents" / "generated"
    write_cases(cases, folder)
    report = evaluate(cases, OllamaClient(settings), settings)
    print_report(report)
    out = {"model": settings.document_model, "dpi": settings.document_dpi, "seed": args.seed,
           "summary": summary(report), "documents": report}
    (folder / "report.json").write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"\ndocuments, truth and report.json written to {folder.relative_to(settings.repo_root)}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
