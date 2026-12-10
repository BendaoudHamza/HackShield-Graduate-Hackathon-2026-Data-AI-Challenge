"""Readable Markdown rendering of an :class:`EvalReport` (the JSON file holds every number)."""

from __future__ import annotations

from vericlaim.evaluation.metrics import DECISIONS, ROUTES, CaseOutcome
from vericlaim.evaluation.runner import EvalReport

#: Bucket edges of the fraud score histogram (the review thresholds are 0.3 and 0.6).
SCORE_BUCKETS = (0.0, 0.1, 0.3, 0.6, 1.0001)


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f} %"


def _matrix(title: str, matrix: dict[str, dict[str, int]], labels: tuple[str, ...]) -> list[str]:
    rows = [f"**{title}** (rows = expected, columns = predicted)", ""]
    rows.append("| expected \\ predicted | " + " | ".join(labels) + " |")
    rows.append("|---" * (len(labels) + 1) + "|")
    for expected in labels:
        counts = matrix.get(expected, {})
        if not any(counts.values()) and expected == "none":
            continue
        rows.append(f"| {expected} | " + " | ".join(str(counts.get(p, 0)) for p in labels) + " |")
    return [*rows, ""]


def _histogram(outcomes: list[CaseOutcome]) -> list[str]:
    rows = ["| fraud score | expected fraud review | other cases |", "|---|---|---|"]
    for low, high in zip(SCORE_BUCKETS, SCORE_BUCKETS[1:], strict=False):
        group = [o for o in outcomes if o.fraud_score is not None and low <= o.fraud_score < high]
        positive = sum(o.expected_route == "fraud_review" for o in group)
        label = f"[{low:.1f}, {min(high, 1.0):.1f}{']' if high > 1 else ')'}"
        rows.append(f"| {label} | {positive} | {len(group) - positive} |")
    return [*rows, ""]


def render_markdown(report: EvalReport) -> str:
    """Markdown report: configuration, headline metrics, matrices, errors, per perturbation."""
    cfg, m = report.config, report.metrics
    fraud = m.fraud
    lines = [
        f"# Evaluation report: {cfg.split} split, {cfg.mode} mode"
        + ("" if cfg.fault == "none" else f", fault `{cfg.fault}`"),
        "",
        "| Setting | Value |",
        "|---|---|",
        f"| dataset | `{cfg.dataset}` ({m.cases} cases, seed {cfg.seed}) |",
        f"| arbiter / LLM | {cfg.mode} ({cfg.model or 'no LLM'}) |",
        f"| contract retrieval | {cfg.retrieval} |",
        f"| fault injected | {cfg.fault} |",
        f"| commit | {cfg.commit or 'unknown'} |",
        f"| run at | {cfg.started_at} |",
        "",
        "## Headline metrics",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| decision accuracy | {_pct(m.decision_accuracy)} |",
        f"| routing accuracy | {_pct(m.routing_accuracy)} |",
        f"| exact match (decision + route + clauses + amount) | {_pct(m.exact_match)} |",
        f"| required clauses cited | {_pct(m.clause_recall)} |",
        f"| eligible amount correct | {_pct(m.amount_accuracy)} ({m.amount_cases} cases) |",
        f"| fraud risk level correct | {_pct(m.risk_accuracy)} ({m.risk_cases} cases) |",
        f"| fraud review precision / recall / F1 | {_pct(fraud.precision)} / "
        f"{_pct(fraud.recall)} / {_pct(fraud.f1)} |",
        f"| valid citations (cited ids found in the EvidenceStore) | "
        f"{_pct(m.valid_citation_rate)} ({m.cited_ids} ids) |",
        f"| decisions with an invalid citation | {m.decisions_with_invalid_citation} |",
        f"| required clause evidence cited in a statement | {_pct(m.clause_support_rate)} |",
        f"| arbiter regenerations | {m.regenerations} |",
        f"| **unsafe automatic payments** | **{m.unsafe_payments}** |",
        f"| crashed cases | {m.crashed} |",
        "| route rates (automatic / human / fraud) | "
        + " / ".join(_pct(m.route_rates[r]) for r in ROUTES)
        + " |",
        f"| latency mean / p50 / p95 / max | {m.latency_ms.mean:.0f} / {m.latency_ms.p50:.0f} / "
        f"{m.latency_ms.p95:.0f} / {m.latency_ms.max:.0f} ms |",
        f"| LLM cost per claim (total) | {m.cost_usd_mean:.5f} USD ({m.cost_usd_total:.4f} USD) |",
        f"| LLM tokens per claim | {m.tokens_mean:.0f} |",
        "",
        "## Confusion matrices",
        "",
        *_matrix("Routes", m.route_confusion, ROUTES),
        *_matrix("Decisions", m.decision_confusion, DECISIONS),
        "## Fraud score distribution",
        "",
        "Thresholds: `medium` from 0.3, `high` from 0.6. A signal is never proof of fraud.",
        "",
        *_histogram(report.outcomes),
        "## Per perturbation",
        "",
        "| Perturbation | Cases | Exact | Decision | Route |",
        "|---|---|---|---|---|",
    ]
    for kind, stats in m.per_perturbation.items():
        lines.append(
            f"| {kind} | {stats['cases']} | {_pct(float(stats['exact']))} | "
            f"{_pct(float(stats['decision']))} | {_pct(float(stats['route']))} |"
        )
    errors = [o for o in report.outcomes if not o.exact]
    lines += ["", "## Cases not exactly right", ""]
    if not errors:
        lines.append("None.")
    else:
        lines += [
            "| Case | Perturbation | Expected | Predicted | Error states |",
            "|---|---|---|---|---|",
        ]
        for o in errors:
            expected = f"{o.expected_decision} / {o.expected_route}"
            predicted = f"{o.decision or 'none'} / {o.route}"
            if not o.clauses_ok:
                predicted += f" (clauses {', '.join(o.clauses) or '-'})"
            if o.amount_ok is False:
                predicted += f" (amount {o.amount})"
            lines.append(
                f"| {o.claim_id} | {o.perturbation} | {expected} | {predicted} | "
                f"{', '.join(o.error_states) or '-'} |"
            )
    lines += ["", "## Errors and failed steps", ""]
    lines.append(
        "Error states: "
        + (", ".join(f"`{k}` × {v}" for k, v in m.error_states.items()) or "none")
        + "."
    )
    lines.append(
        "Failed or timed-out steps: "
        + (", ".join(f"`{k}` × {v}" for k, v in m.step_failures.items()) or "none")
        + "."
    )
    return "\n".join(lines) + "\n"
