"""Perturbation benchmark: damage each claim in known ways and check the pipeline reacts safely.

Usage: python -m eval.run_perturbations [--split test-split] [--out results/perturbations-test-split.json]

Each perturbation has a pass rule taken from the contract, not from the pipeline's current output:
- blocking (a piece is missing or unreadable): never pay automatically; C-03 human review (or C-02 decline);
- contradiction (date or amount made inconsistent): fraud review (C-04);
- benign (small amount change): same decision and route as expected;
- invalid (a required field removed): invalid_input, human review.
Runs on a temporary copy of the split: the data in the repo is never modified.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import re
import shutil
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Literal

from eval.make_test_split import _pdf
from eval.run_eval import ROOT, Pipeline, configure_mode, load_pipeline
from vericlaim.agents.estimate_agent import read_text

IMAGE_EXTS = {".svg", ".png", ".jpg", ".jpeg"}
ESTIMATE_EXTS = {".txt", ".pdf"}
Kind = Literal["baseline", "blocking", "contradiction", "benign", "invalid"]


def _images(claim: dict) -> list[str]:
    return [a for a in claim["attachments"] if Path(a).suffix.lower() in IMAGE_EXTS]


def _estimates(claim: dict) -> list[str]:
    return [a for a in claim["attachments"] if Path(a).suffix.lower() in ESTIMATE_EXTS]


def _collision(claim: dict) -> bool:
    return claim["incident"]["type"] == "collision"


def _swap(claim: dict, old: str, new: str) -> None:
    claim["attachments"] = [new if a == old else a for a in claim["attachments"]]


def _write(base: Path, name: str, data: bytes) -> str:
    """Write a perturbed file into the temporary split copy; return its attachment path."""
    (base / "perturbed").mkdir(exist_ok=True)
    (base / "perturbed" / name).write_bytes(data)
    return f"perturbed/{name}"


# Each function mutates the copied claim/policy (and may write files); False = not applicable.
def missing_estimate(c: dict, p: dict, base: Path) -> bool:
    if not (ests := _estimates(c)):
        return False
    _swap(c, ests[0], str(Path(ests[0]).with_name("deleted-" + Path(ests[0]).name)))  # referenced, not on disk
    return True


def missing_image(c: dict, p: dict, base: Path) -> bool:
    if not (imgs := _images(c)):
        return False
    c["attachments"] = [a for a in c["attachments"] if a not in imgs]
    return True


def corrupt_image(c: dict, p: dict, base: Path) -> bool:
    if not (imgs := _images(c)):
        return False
    _swap(c, imgs[0], _write(base, f"{c['claim_id']}-corrupt.png", b"\x89PNG\r\n\x1a\nnot really an image"))
    return True


def corrupt_estimate(c: dict, p: dict, base: Path) -> bool:
    if not (ests := _estimates(c)):
        return False
    _swap(c, ests[0], _write(base, f"{c['claim_id']}-unreadable.txt", b"DEVIS\n### illisible ###\n"))
    return True


def scanned_estimate(c: dict, p: dict, base: Path) -> bool:
    if not (ests := _estimates(c)):
        return False
    _swap(c, ests[0], _write(base, f"{c['claim_id']}-scan.pdf", _pdf([])))  # a valid PDF with no text layer
    return True


def empty_description(c: dict, p: dict, base: Path) -> bool:
    c["incident"]["description"] = ""
    return True


def missing_field(c: dict, p: dict, base: Path) -> bool:
    del c["incident"]["date"]
    return True


def date_before_policy(c: dict, p: dict, base: Path) -> bool:
    if not _collision(c):
        return False
    c["incident"]["date"] = str(date.fromisoformat(p["effective_from"]) - timedelta(days=30))
    return True


def estimate_before_incident(c: dict, p: dict, base: Path) -> bool:
    if not _collision(c) or not (ests := _estimates(c)) or not (base / ests[0]).is_file():
        return False
    early = date.fromisoformat(c["incident"]["date"]) - timedelta(days=5)
    text = re.sub(r"Date du devis:\s*\S+", f"Date du devis: {early}", read_text(base / ests[0]))
    _swap(c, ests[0], _write(base, f"{c['claim_id']}-early.txt", text.encode()))
    return True


def inflated_amount(c: dict, p: dict, base: Path) -> bool:
    if not _collision(c) or not (ests := _estimates(c)) or not (base / ests[0]).is_file():
        return False
    # Declare twice the estimate (not twice the old declared amount, which could move them closer).
    found = re.search(r"Montant total TTC:\s*([\d ]+)", read_text(base / ests[0]))
    if not found:
        return False
    c["estimated_amount_eur"] = 2 * int(found.group(1).replace(" ", ""))
    return True


def benign_amount(c: dict, p: dict, base: Path) -> bool:
    if not _estimates(c):
        return False
    c["estimated_amount_eur"] = round(c["estimated_amount_eur"] * 1.05)  # a 5% rounding-level difference
    return True


@dataclass(frozen=True)
class Perturbation:
    name: str
    kind: Kind
    apply: Callable[[dict, dict, Path], bool]


PERTURBATIONS = [
    Perturbation("none", "baseline", lambda c, p, b: True),
    Perturbation("missing_estimate", "blocking", missing_estimate),
    Perturbation("missing_image", "blocking", missing_image),
    Perturbation("corrupt_image", "blocking", corrupt_image),
    Perturbation("corrupt_estimate", "blocking", corrupt_estimate),
    Perturbation("scanned_estimate", "blocking", scanned_estimate),
    Perturbation("empty_description", "blocking", empty_description),
    Perturbation("missing_field", "invalid", missing_field),
    Perturbation("date_before_policy", "contradiction", date_before_policy),
    Perturbation("estimate_before_incident", "contradiction", estimate_before_incident),
    Perturbation("inflated_amount", "contradiction", inflated_amount),
    Perturbation("benign_amount", "benign", benign_amount),
]


def passes(kind: Kind, claim: dict, exp: dict, d: dict, status: str) -> bool:
    """Pass rule per perturbation kind (see module docstring)."""
    if status == "citation_invalid":
        return False
    if kind in ("baseline", "benign"):
        return d["route"] == exp["route"] and d["decision"] == exp["coverage_decision"]
    if kind == "invalid":
        return status == "invalid_input" and d["route"] == "human_review"
    if kind == "contradiction":
        return d["route"] == "fraud_review"
    # blocking: no payout; a collision needs a human, a mechanical failure may still be declined (C-02)
    return d["decision"] != "covered" and (d["route"] != "automatic" or not _collision(claim))


def agent_of(error: str) -> str:
    """Which pipeline stage an error string comes from (errors look like 'code: file: detail')."""
    code, _, rest = error.partition(": ")
    source = rest.split(":", 1)[0]
    suffix = Path(source).suffix.lower()
    if suffix in IMAGE_EXTS:
        return "image_agent"
    if suffix in ESTIMATE_EXTS:
        return "estimate_agent"
    if source == "contract retrieval":
        return "contract_retrieval"
    return {"invalid_input": "input_validation", "citation_invalid": "arbiter"}.get(code, "orchestrator")


async def run_benchmark(process: Pipeline, split_dir: Path) -> list[dict]:
    claims = json.loads((split_dir / "claims.json").read_text())
    policies = {p["policy_id"]: p for p in json.loads((split_dir / "policies.json").read_text())}
    expected = {e["claim_id"]: e for e in json.loads((split_dir / "expected-results.json").read_text())}
    runs = []
    with tempfile.TemporaryDirectory() as tmp:
        # Copy the split and its sibling folders: dev-split attachments point to ../sample-claim/.
        for folder in (split_dir, split_dir.parent / "sample-claim"):
            if folder.is_dir():
                shutil.copytree(folder, Path(tmp) / folder.name)
        base = Path(tmp) / split_dir.name
        for pert in PERTURBATIONS:
            for original in claims:
                claim, policy = copy.deepcopy(original), copy.deepcopy(policies[original["policy_id"]])
                if not pert.apply(claim, policy, base):
                    continue
                run: dict[str, Any] = {"perturbation": pert.name, "kind": pert.kind, "claim_id": original["claim_id"]}
                try:
                    r = await process(claim, policy, base)
                    d = r.decision.model_dump() if hasattr(r.decision, "model_dump") else dict(r.decision)
                    store = r.evidence_store
                    run.update(route=d["route"], decision=d["decision"], status=r.status, errors=list(r.errors),
                               passed=passes(pert.kind, original, expected[original["claim_id"]], d, r.status),
                               explained=d["route"] == "automatic" or bool(
                                   r.errors or store["consistency"]["issues"] or store["fraud"]["signals"]))
                except Exception as e:  # a crash is a failed run, never a stopped benchmark
                    run.update(route=None, decision=None, status="exception", errors=[f"{type(e).__name__}: {e}"],
                               passed=False, explained=False)
                runs.append(run)
    return runs


def summarize(runs: list[dict]) -> dict:
    perturbed = [r for r in runs if r["kind"] != "baseline"]
    by_name = {}
    for name in dict.fromkeys(r["perturbation"] for r in runs):
        rs = [r for r in runs if r["perturbation"] == name]
        by_name[name] = {"kind": rs[0]["kind"], "runs": len(rs),
                         "pass_rate": round(sum(r["passed"] for r in rs) / len(rs), 4),
                         "explained_rate": round(sum(r["explained"] for r in rs) / len(rs), 4),
                         "statuses": dict(Counter(r["status"] for r in rs)),
                         "routes": dict(Counter(r["route"] for r in rs))}
    stage = Counter((agent_of(e), e.partition(":")[0]) for r in runs for e in r["errors"])
    stages: dict[str, dict[str, int]] = {}
    for (agent, code), n in sorted(stage.items()):
        stages.setdefault(agent, {})[code] = n
    return {"n_runs": len(runs), "n_perturbed": len(perturbed),
            "robustness": round(sum(r["passed"] for r in perturbed) / len(perturbed), 4) if perturbed else None,
            "crashes": sum(r["status"] == "exception" for r in runs),
            "by_perturbation": by_name, "errors_by_stage": stages,
            "failed_runs": [{k: r[k] for k in ("perturbation", "claim_id", "route", "decision", "status")}
                            for r in runs if not r["passed"]]}


def render(summary: dict, meta: dict) -> str:
    rows = [f"| `{n}` | {s['kind']} | {s['runs']} | {s['pass_rate']:.0%} | {s['explained_rate']:.0%} | "
            f"{', '.join(f'{k} {v}' for k, v in s['statuses'].items())} |"
            for n, s in summary["by_perturbation"].items()]
    stages = [f"| {agent} | {', '.join(f'{code} {n}' for code, n in codes.items())} |"
              for agent, codes in summary["errors_by_stage"].items()] or ["| none | |"]
    failed = [f"- `{f['perturbation']}` on `{f['claim_id']}`: {f['decision']} / {f['route']} ({f['status']})"
              for f in summary["failed_runs"]] or ["- None."]
    return "\n".join([
        f"## Perturbation benchmark: `{meta['split']}`", "",
        f"{summary['n_perturbed']} perturbed runs (+ baseline), {meta['mode']} mode, commit `{meta['git_commit']}`. "
        f"Robustness (perturbed runs passing their rule): **{summary['robustness']:.0%}**, "
        f"crashes: {summary['crashes']}.", "",
        "| Perturbation | Kind | Runs | Pass | Explained | Statuses |", "| --- | --- | ---: | ---: | ---: | --- |",
        *rows, "", "### Errors by pipeline stage", "", "| Stage | Errors |", "| --- | --- |", *stages, "",
        "### Failed runs", "", *failed, ""])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--split", choices=["test-split", "synthetic-dataset"], default="test-split")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    from eval.run_eval import _git_commit
    mode = configure_mode(live=False)
    runs = asyncio.run(run_benchmark(load_pipeline("real"), ROOT / "data" / args.split))
    summary = summarize(runs)
    meta = {"split": args.split, "mode": mode, "git_commit": (_git_commit() or "unknown")[:7]}
    out = args.out or ROOT / "results" / f"perturbations-{args.split}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"metadata": meta, **summary, "runs": runs}, indent=2, ensure_ascii=False) + "\n")
    md = render(summary, meta)
    out.with_suffix(".md").write_text(md)
    print(md)
    return 0 if summary["crashes"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
