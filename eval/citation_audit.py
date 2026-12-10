"""Citation support audit sheet (PROTOCOL section 4): does the cited evidence actually back each statement?

The citation validator only checks that every cited id exists. This script builds a sheet for a manual check of
*support*: one row per reason of the decision (rule, statement, cited evidence ids with their text, cited clauses with
their text), with empty columns for two reviewers.

Case selection is fixed before anyone reads an output: 20 cases, per split a quota (public4 4, dev 5, hidden 8,
docpert 3). Within a split the cases are grouped by (scenario, perturbation), each kit case alone; the first case
of each group (id order) is a candidate, and ``Random(20261212)`` picks the quota among the candidates (all of them
when there are fewer).

    python -m eval.citation_audit --run public4=results/eval/public4 --run dev=results/eval/dev \
        --run hidden=<hidden run dir> --run docpert=results/eval/docpert \
        --out results/eval/citation_audit/sheet.csv

    python -m eval.citation_audit --summarise results/eval/citation_audit/sheet.csv   # once the sheet is filled in

Labels come from each split's labels file (public4: the kit's expected-results.json). Report only.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path
from random import Random

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
LABELS = {"public4": ROOT / "data" / "synthetic-dataset" / "expected-results.json",
          "dev": ROOT / "eval" / "splits" / "dev" / "labels.json",
          "hidden": ROOT / "eval" / "splits" / "hidden" / "labels.json",
          "docpert": ROOT / "eval" / "splits" / "docpert" / "labels.json"}
QUOTA = {"public4": 4, "dev": 5, "hidden": 8, "docpert": 3}
SEED = 20261212
COLUMNS = ["row", "split", "claim_id", "scenario", "perturbation", "decision", "route", "rule_id", "statement",
           "evidence_cited", "clauses_cited", "support_A", "support_B", "note"]


def clauses() -> dict[str, str]:
    text = CONTRACT.read_text(encoding="utf-8")
    out = {}
    for m in re.finditer(r"^## Clause (C-\d+) - (.+?)\n(.*?)(?=^## |\Z)", text, flags=re.M | re.S):
        out[m.group(1)] = f"{m.group(2).strip()}: {' '.join(m.group(3).split())}"
    return out


def select(split: str, labels: list[dict], available: set[str]) -> list[dict]:
    firsts: dict[tuple, dict] = {}
    for lab in sorted(labels, key=lambda x: x["claim_id"]):
        if lab["claim_id"] in available:
            # the kit's labels have no scenario: each kit case is its own group
            key = (lab["scenario"], lab.get("perturbation")) if lab.get("scenario") else (lab["claim_id"],)
            firsts.setdefault(key, lab)
    candidates = list(firsts.values())
    rng = Random(f"{SEED}-{split}")
    picked = candidates if len(candidates) <= QUOTA[split] else rng.sample(candidates, QUOTA[split])
    return sorted(picked, key=lambda x: x["claim_id"])


def rows_for(split: str, lab: dict, run: Path, clause_text: dict[str, str]) -> list[dict]:
    cid = lab["claim_id"]
    decision = json.loads((run / cid / "decision.json").read_text(encoding="utf-8"))
    store = json.loads((run / cid / "evidence_store.json").read_text(encoding="utf-8"))
    evs = {e["evidence_id"]: e for e in store["evidences"]}
    rows = []
    for reason in decision.get("reasons", []):
        ev_lines = [f"{i}: {evs[i]['claim'] if i in evs else '(missing)'}" for i in reason.get("evidence_ids", [])]
        cl_lines = [f"{c}: {clause_text.get(c, '(missing)')}" for c in reason.get("clause_ids", [])]
        rows.append({"split": split, "claim_id": cid, "scenario": lab.get("scenario") or "",
                     "perturbation": lab.get("perturbation") or "", "decision": decision["decision"],
                     "route": decision["route"], "rule_id": reason["rule_id"], "statement": reason["statement"],
                     "evidence_cited": "\n".join(ev_lines), "clauses_cited": "\n".join(cl_lines),
                     "support_A": "", "support_B": "", "note": ""})
    return rows


def build(runs: dict[str, Path]) -> list[dict]:
    clause_text = clauses()
    rows: list[dict] = []
    for split, run in runs.items():
        labels = json.loads(LABELS[split].read_text(encoding="utf-8"))
        available = {p.name for p in run.iterdir() if (p / "decision.json").is_file()}
        for lab in select(split, labels, available):
            rows.extend(rows_for(split, lab, run, clause_text))
    for i, r in enumerate(rows, 1):
        r["row"] = i
    return rows


GRADES = ("yes", "partly", "no")


def summarise(path: Path) -> dict:
    """Support rates per reviewer (yes / partly / no) and the agreement between the two reviewers."""
    rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
    out: dict = {"statements": len(rows), "cases": len({r["claim_id"] for r in rows})}
    for who in ("A", "B"):
        grades = [r[f"support_{who}"].strip().lower() for r in rows]
        filled = [g for g in grades if g in GRADES]
        out[who] = {"filled": len(filled), **{g: filled.count(g) for g in GRADES},
                    "supported_rate": round(filled.count("yes") / len(filled), 4) if filled else None}
    both = [(r["support_A"].strip().lower(), r["support_B"].strip().lower()) for r in rows]
    both = [(a, b) for a, b in both if a in GRADES and b in GRADES]
    out["agreement"] = round(sum(a == b for a, b in both) / len(both), 4) if both else None
    out["disagreements"] = [r["row"] for r in rows if r["support_A"].strip().lower() in GRADES
                            and r["support_B"].strip().lower() in GRADES
                            and r["support_A"].strip().lower() != r["support_B"].strip().lower()]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the citation support audit sheet.")
    ap.add_argument("--run", action="append", help="split=run_dir (repeat)")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--summarise", type=Path, help="filled sheet: print and write <sheet>.summary.json")
    args = ap.parse_args(argv)
    if args.summarise:
        summary = summarise(args.summarise)
        args.summarise.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(json.dumps(summary, indent=2))
        return 0
    if not args.run or not args.out:
        ap.error("--run and --out are required to build the sheet")
    runs = {}
    for item in args.run:
        split, _, path = item.partition("=")
        if split not in QUOTA:
            ap.error(f"unknown split {split!r}")
        runs[split] = Path(path)
    rows = build(runs)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="", encoding="utf-8-sig") as fh:  # BOM: opens cleanly in Excel
        writer = csv.DictWriter(fh, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len({r['claim_id'] for r in rows})} cases, {len(rows)} statements -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
