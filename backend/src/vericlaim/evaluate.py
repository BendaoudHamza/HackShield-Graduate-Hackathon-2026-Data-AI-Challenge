"""Measure the pipeline on one set of the mock dataset (spec 004): run every claim with the real models, compare each
decision with its label, and compute the measures of the plan (section 10) and RESULTS_EXPECTATIONS.md.

    VERICLAIM_DATABASE_URL=postgresql+psycopg://vericlaim:vericlaim@localhost:5432/vericlaim_eval \\
        uv run python -m vericlaim eval data/mock-dataset/dev [--without documents|images]

It empties its database first, so it only runs on a database whose name starts with vericlaim_eval (E8). "Today" is
fixed to 2026-12-10 (E7). It measures and does not gate: the exit code is 0 even when cases fail. The results go to
results/eval-<set>.json (every measure) and results/eval-<set>-cases.csv (one line per claim).
"""

from __future__ import annotations

import csv
import json
import math
import subprocess
import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import make_url

from vericlaim import documents, orchestrator
from vericlaim.__main__ import differences
from vericlaim.citations import unknown_citations
from vericlaim.config import Settings, get_settings
from vericlaim.db import AgentRunRow, ClaimRow, DocumentExtractionRow, init_db, new_session
from vericlaim.doc_eval import score_case
from vericlaim.store import load_dataset

TODAY = date(2026, 12, 10)
SCORE_BINS = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]


@dataclass
class CaseResult:
    """One claim of the set: its label, what the pipeline decided, and how long each agent took."""

    claim_id: str
    group: str
    scenario: str
    expected: dict[str, Any]
    suspicious: bool
    skipped: str | None = None  # why the claim was not run (a real photo not downloaded)
    decision: dict[str, Any] = field(default_factory=dict)  # the DecisionRecord
    problems: list[str] = field(default_factory=list)  # what differs from the label
    flagged: bool = False  # rule 5 would fire on the EvidenceStore: score >= 0.5 or inconsistent (E4)
    store_score: float = 0.0
    store_signals: list[str] = field(default_factory=list)
    unknown_citations: int = 0
    damage_found: bool = False  # an image record says "damage"
    seconds: float = 0.0
    agent_seconds: dict[str, float] = field(default_factory=dict)
    agent_errors: list[str] = field(default_factory=list)  # agents whose run ended with an error
    error: str | None = None  # the pipeline itself raised

    @property
    def correct(self) -> bool:
        return self.skipped is None and self.error is None and not self.problems


# --------------------------------------------------------------------------- the measures (pure functions)


def rate(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def p95(values: list[float]) -> float | None:
    """The nearest-rank 95th percentile."""
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)], 2)


def ran(results: list[CaseResult]) -> list[CaseResult]:
    return [r for r in results if r.skipped is None]


def accuracy(results: list[CaseResult]) -> dict[str, Any]:
    """E9: a claim is correct when decision, route, fraud risk, clauses and (if paid) the eligible amount match."""
    done = ran(results)
    by_group: dict[str, list[CaseResult]] = {}
    for r in done:
        by_group.setdefault(r.group, []).append(r)
    fields = {"decision": "coverage_decision", "route": "route", "fraud_risk": "fraud_risk",
              "citations": "required_citations", "eligible": "eligible"}
    per_field = {name: rate(sum(not any(p.startswith(key) for p in r.problems) for r in done), len(done))
                 for name, key in fields.items()}
    return {"correct": sum(r.correct for r in done), "of": len(done), "rate": rate(sum(r.correct for r in done),
                                                                                 len(done)),
            "per_group": {g: {"correct": sum(r.correct for r in rs), "of": len(rs)} for g, rs in by_group.items()},
            "per_field": per_field}


def routes(results: list[CaseResult]) -> dict[str, Any]:
    """Precision and recall of each route, the review rate, and the wrong automatic payments (the costly error)."""
    done = [r for r in ran(results) if r.error is None]
    out: dict[str, Any] = {}
    for route in ("automatic", "human_review", "fraud_review"):
        got = [r for r in done if r.decision.get("route") == route]
        want = [r for r in done if r.expected.get("route") == route]
        hit = [r for r in got if r.expected.get("route") == route]
        out[route] = {"precision": rate(len(hit), len(got)), "recall": rate(len(hit), len(want)),
                      "decided": len(got), "labelled": len(want)}
    wrong_paid = [r.claim_id for r in done
                  if (r.decision.get("decision"), r.decision.get("route")) == ("covered", "automatic")
                  and (r.expected.get("coverage_decision"), r.expected.get("route")) != ("covered", "automatic")]
    out["review_rate"] = rate(sum(r.decision.get("route") != "automatic" for r in done), len(done))
    out["wrong_automatic_payments"] = wrong_paid
    return out


def fraud(results: list[CaseResult]) -> dict[str, Any]:
    """E4: the EvidenceStore's flag (score >= 0.5 or inconsistent, before D1) against the planted label."""
    done = [r for r in ran(results) if r.error is None]
    tp = [r for r in done if r.flagged and r.suspicious]
    fp = [r for r in done if r.flagged and not r.suspicious]
    fn = [r for r in done if not r.flagged and r.suspicious]
    tn = [r for r in done if not r.flagged and not r.suspicious]
    precision, recall = rate(len(tp), len(tp) + len(fp)), rate(len(tp), len(tp) + len(fn))
    f1 = round(2 * precision * recall / (precision + recall), 3) if precision and recall else None
    histogram = [0] * (len(SCORE_BINS) - 1)
    for r in done:
        histogram[min(int(r.store_score * 10), len(histogram) - 1)] += 1

    def example(rows: list[CaseResult]) -> dict[str, Any] | None:
        return {"claim_id": rows[0].claim_id, "scenario": rows[0].scenario, "score": rows[0].store_score,
                "signals": rows[0].store_signals} if rows else None

    return {"confusion": {"tp": len(tp), "fp": len(fp), "fn": len(fn), "tn": len(tn)}, "precision": precision,
            "recall": recall, "f1": f1, "threshold": 0.5,
            "score_histogram": {f"{a:.1f}-{b:.1f}": n for a, b, n in zip(SCORE_BINS, SCORE_BINS[1:], histogram,
                                                                          strict=False)},
            "false_positive": example(fp), "false_negative": example(fn)}


def citations(results: list[CaseResult]) -> dict[str, Any]:
    """Every cited id exists (target 100 %), and the clauses the label requires are cited (support)."""
    done = [r for r in ran(results) if r.error is None]
    cited = sum(len(r.decision.get("citations", [])) for r in done)
    unknown = sum(r.unknown_citations for r in done)
    labelled = [r for r in done if r.expected.get("required_citations")]
    supported = [r for r in labelled if set(r.expected["required_citations"]) <= set(r.decision.get("citations", []))]
    return {"existence_rate": rate(cited - unknown, cited), "decisions_with_invalid_citation":
            sum(r.decision.get("error_state") == "citation_invalid" for r in done),
            "support_rate": rate(len(supported), len(labelled)), "schema_errors": sum(r.error is not None
                                                                                      for r in ran(results)),
            "regenerations": 0}


def photos(results: list[CaseResult]) -> dict[str, Any]:
    """On the real photos: damage found on the damaged ones, none on the others."""
    done = [r for r in ran(results) if r.group == "photo" and r.error is None]
    damaged = [r for r in done if r.expected.get("route") == "automatic"]
    clean = [r for r in done if r.expected.get("route") != "automatic"]
    return {"damaged_found": sum(r.damage_found for r in damaged), "damaged": len(damaged),
            "clean_without_damage": sum(not r.damage_found for r in clean), "clean": len(clean),
            "skipped": sum(r.skipped is not None for r in results if r.group == "photo")}


def latency(results: list[CaseResult]) -> dict[str, Any]:
    done = [r for r in ran(results) if r.error is None]
    agents = sorted({a for r in done for a in r.agent_seconds} | {a for r in done for a in r.agent_errors})
    per_agent = {}
    for agent in agents:
        runs = [r for r in done if agent in r.agent_seconds or agent in r.agent_errors]
        values = [r.agent_seconds[agent] for r in runs if agent in r.agent_seconds]
        per_agent[agent] = {"mean_s": round(sum(values) / len(values), 2) if values else None, "p95_s": p95(values),
                            "runs": len(runs), "failure_rate": rate(sum(agent in r.agent_errors for r in runs),
                                                                    len(runs))}
    totals = [r.seconds for r in done]
    return {"claim_mean_s": round(sum(totals) / len(totals), 2) if totals else None, "claim_p95_s": p95(totals),
            "per_agent": per_agent, "cost_per_claim_eur": 0.0}


def document_fields(scores: list[dict[str, dict[str, Any]]]) -> dict[str, Any]:
    """Each field of the documents as correct / wrong / missed / invented (doc_eval's four results)."""
    per_field: dict[str, dict[str, int]] = {}
    for fields in scores:
        for name, outcome in fields.items():
            counts = per_field.setdefault(name, {"correct": 0, "wrong": 0, "missed": 0, "invented": 0})
            if outcome.get("result") in counts:
                counts[outcome["result"]] += 1
    return {"documents": len(scores), "per_field": per_field}


# --------------------------------------------------------------------------- running a set


def _expected(folder: Path) -> tuple[list[dict], dict[str, dict], dict[str, dict]]:
    read = lambda name: json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))  # noqa: E731
    return read("cases"), {e["claim_id"]: e for e in read("expected-results")}, read("expected-documents")


def run_set(folder: Path, models: orchestrator.Models, settings: Settings) -> tuple[list[CaseResult], dict]:
    """Load the set, run every claim whose photos are present, and score the documents."""
    cases, expected, truths = _expected(folder)
    photo_dir = settings.repo_root / "data" / "car-damage-photos"
    results: list[CaseResult] = []
    with new_session() as session:
        load_dataset(session, settings, folder)
        for case in cases:
            claim_id = case["claim_id"]
            result = CaseResult(claim_id, case["group"], case["scenario"], expected[claim_id], case["suspicious"])
            results.append(result)
            missing = [name for name in case["needs"] if not (photo_dir / name).is_file()]
            if missing:
                result.skipped = f"photo not downloaded: {', '.join(missing)}"
                continue
            started = time.monotonic()
            try:
                record = orchestrator.run_claim(session, claim_id, models, settings)
            except Exception as exc:  # noqa: BLE001 - one broken claim is a measured failure, not a stop
                session.rollback()
                result.error = f"{type(exc).__name__}: {exc}"
                continue
            result.seconds = round(time.monotonic() - started, 2)
            result.decision = record.model_dump(mode="json")
            result.problems = differences(record, expected[claim_id])
            want = expected[claim_id].get("eligible_amount_eur")
            if want is not None and record.eligible_amount_eur != want:
                result.problems.append(f"eligible: expected {want}, got {record.eligible_amount_eur}")
            store = orchestrator.build_store(session, claim_id)
            result.store_score, result.store_signals = store.fraud.score, list(store.fraud.signals)
            result.flagged = store.fraud.score >= 0.5 or store.consistency.status == "inconsistent"
            _, clause_ids = orchestrator.contract_clauses(session, session.get(ClaimRow, claim_id))
            result.unknown_citations = len(unknown_citations(record, store, clause_ids))
            result.damage_found = any(e.source_type == "image" and e.attributes.get("level") == "damage"
                                      for e in store.evidences)
            for run in session.scalars(select(AgentRunRow).where(AgentRunRow.claim_id == claim_id)):
                if run.status == "error":
                    result.agent_errors.append(run.agent)
                elif run.seconds is not None:
                    result.agent_seconds[run.agent] = round(run.seconds, 2)
        scores = []
        for path, truth in truths.items():
            row = session.scalar(select(DocumentExtractionRow).where(DocumentExtractionRow.path == path)
                                 .order_by(DocumentExtractionRow.created_at.desc()).limit(1))
            if row is not None:
                scores.append(score_case(truth, documents._copy_row(row)))
    return results, document_fields(scores)


def measures(results: list[CaseResult], document_scores: dict) -> dict[str, Any]:
    return {"counts": {"claims": len(results), "run": len(ran(results)),
                       "skipped": [f"{r.claim_id}: {r.skipped}" for r in results if r.skipped],
                       "errors": [f"{r.claim_id}: {r.error}" for r in results if r.error]},
            "accuracy": accuracy(results), "routes": routes(results), "fraud": fraud(results),
            "citations": citations(results), "documents": document_scores, "photos": photos(results),
            "latency": latency(results),
            "failures": [{"claim_id": r.claim_id, "group": r.group, "scenario": r.scenario, "problems": r.problems,
                          "error": r.error} for r in ran(results) if not r.correct]}


def _commit(repo_root: Path) -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=repo_root, capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def write_results(set_name: str, results: list[CaseResult], measured: dict, header: dict, out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"eval-{set_name}.json"
    target.write_text(json.dumps({**header, **measured}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (out / f"eval-{set_name}-cases.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["claim_id", "group", "scenario", "expected_decision", "expected_route", "expected_risk",
                         "decision", "route", "risk", "rule", "correct", "problems", "seconds", "skipped"])
        for r in results:
            d = r.decision
            writer.writerow([r.claim_id, r.group, r.scenario, r.expected.get("coverage_decision"),
                             r.expected.get("route"), r.expected.get("fraud_risk"), d.get("decision"), d.get("route"),
                             d.get("fraud_risk"), d.get("rule"), r.correct, " | ".join(r.problems) or r.error or "",
                             r.seconds, r.skipped or ""])
    return target


def summary(set_name: str, measured: dict) -> str:
    a, ro, fr, ci, la = (measured[k] for k in ("accuracy", "routes", "fraud", "citations", "latency"))
    skipped = len(measured["counts"]["skipped"])
    lines = [f"{set_name}: {a['correct']}/{a['of']} correct ({a['rate']}), {skipped} skipped",
             "  per group: " + ", ".join(f"{g} {v['correct']}/{v['of']}" for g, v in a["per_group"].items()),
             f"  automatic route precision {ro['automatic']['precision']}, wrong automatic payments "
             f"{len(ro['wrong_automatic_payments'])}, review rate {ro['review_rate']}",
             f"  fraud precision {fr['precision']}, recall {fr['recall']}, F1 {fr['f1']} {fr['confusion']}",
             f"  citations exist {ci['existence_rate']}, support {ci['support_rate']}",
             f"  latency per claim mean {la['claim_mean_s']} s, p95 {la['claim_p95_s']} s"]
    for failure in measured["failures"]:
        lines.append(f"  x {failure['claim_id']} {failure['scenario']}: "
                     + ("; ".join(failure["problems"]) or failure["error"] or ""))
    return "\n".join(lines)


def main(folder: Path, without: str | None = None) -> int:
    settings = get_settings()
    database = make_url(settings.database_url).database or ""
    if not database.startswith("vericlaim_eval"):
        print(f"refused: the eval empties its database, and {database!r} does not start with 'vericlaim_eval'. "
              "Set VERICLAIM_DATABASE_URL to a vericlaim_eval database.")
        return 2
    settings.today = TODAY
    init_db(reset=True)
    models = orchestrator.default_models(settings, images=without != "images", read_documents=without != "documents",
                                         read_sides=without != "sides")
    with orchestrator.one_run_at_a_time:
        results, document_scores = run_set(folder, models, settings)
    if models.documents is not None:
        models.documents.unload()
    measured = measures(results, document_scores)
    set_name = folder.name + (f"-without-{without}" if without else "")
    header = {"set": set_name, "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
              "commit": _commit(settings.repo_root), "today": TODAY.isoformat(), "database": database,
              "models": {"documents": getattr(models.documents, "model", None),
                         "damage": getattr(models.detector, "name", None),
                         "parts": getattr(models.locator, "name", None)}}
    target = write_results(set_name, results, measured, header, settings.repo_root / "results")
    print(summary(set_name, measured))
    print(f"written to {target}")
    return 0

