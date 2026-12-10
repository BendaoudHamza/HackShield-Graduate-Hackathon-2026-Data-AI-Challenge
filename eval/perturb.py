"""Perturbed copies of dev and hidden claims, each with an explicitly defined expected behaviour.

Originals are never modified: every case is a self-contained folder (claims.json with one
claim, policies.json, attachments/) under the given work directory.

Perturbations: drop one attachment, shift the incident date by +/-200 days, truncate or
corrupt the estimate, replace an image with random bytes, inflate the declared amount x3,
remove the policy reference, malformed JSON.
"""

import json
import random
import shutil
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from vericlaim.config import SYNTHETIC_CLAIMS, SYNTHETIC_EXPECTED, SYNTHETIC_POLICIES

REPO_ROOT = Path(__file__).resolve().parents[1]
HIDDEN_DIR = REPO_ROOT / "data" / "hidden-eval"
SEED = 2026
# Processing date of every evaluation run (incident dates after it are invalid input). Fixed so the
# metrics do not depend on the day `evaluate` runs; the datasets' incidents are all in 2026.
EVAL_PROCESSING_DATE = date(2026, 12, 10)
KINDS = [
    "drop_attachment",
    "shift_date_plus_200",
    "shift_date_minus_200",
    "truncate_estimate",
    "corrupt_estimate",
    "image_random_bytes",
    "inflate_amount_x3",
    "remove_policy_reference",
    "malformed_json",
]


@dataclass
class Expectation:
    """What a correct system must do for a perturbed case (beyond 'usable and explained')."""

    routes: list[str] | None = None  # allowed routes; None = any
    decision: str | None = None
    error_state: str | None = None
    citation: str | None = None
    signal: str | None = None
    note: str = ""


@dataclass
class PerturbationCase:
    """One perturbed claim ready to run."""

    case_id: str
    kind: str
    base_set: str
    base_claim_id: str
    claims_path: Path
    claim_id: str
    expected: Expectation
    details: str = ""
    error_perturbation: bool = False
    meta: dict[str, Any] = field(default_factory=dict)


def _load_base(
    claims_path: Path, policies_path: Path, claim_id: str
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    claims = json.loads(claims_path.read_text(encoding="utf-8"))
    claim = next(c for c in claims if c["claim_id"] == claim_id)
    policies = json.loads(policies_path.read_text(encoding="utf-8"))
    policy = next((p for p in policies if p["policy_id"] == claim.get("policy_id")), None)
    return claim, policy


def _materialize(claim: dict[str, Any], src_dir: Path, case_dir: Path) -> dict[str, Any]:
    """Copy the claim's attachments into case_dir/attachments and rewrite paths to them."""
    att_dir = case_dir / "attachments"
    att_dir.mkdir(parents=True, exist_ok=True)
    new_paths = []
    for rel in claim.get("attachments", []):
        src = (src_dir / rel).resolve()
        if src.is_file():
            shutil.copy2(src, att_dir / src.name)
        new_paths.append(f"attachments/{Path(rel).name}")
    return {**claim, "attachments": new_paths}


def _expectations(
    kind: str, base: dict[str, Any], policy: dict[str, Any] | None, new_date: date | None
) -> Expectation:
    """Expected behaviour from the base label and the contract rules (not from the pipeline)."""
    decision, route, cites = base["coverage_decision"], base["route"], base["required_citations"]
    if kind == "drop_attachment":
        if decision == "not_covered":
            return Expectation(decision="not_covered", note="exclusion/coverage/period rules precede C-03")
        if route == "human_review":
            return Expectation(routes=["human_review"], note="already under review")
        return Expectation(routes=["human_review"], citation="C-03", note="required evidence now missing")
    if kind.startswith("shift_date"):
        start = policy.get("effective_from") if policy else None
        end = policy.get("effective_to") if policy else None
        assert new_date is not None
        if new_date > EVAL_PROCESSING_DATE:  # an error state precedes every coverage rule (R1)
            return Expectation(
                routes=["human_review"], error_state="invalid_input", note="incident date now in the future"
            )
        if decision == "not_covered" and "C-02" in cites:
            return Expectation(decision="not_covered", note="exclusion still applies")
        if not (start and end):
            return Expectation(routes=["human_review"], citation="C-01", note="period unknown")
        if not date.fromisoformat(start) <= new_date <= date.fromisoformat(end):
            return Expectation(decision="not_covered", citation="C-01", note="date now outside the period")
        return Expectation(note="date still inside the period: only a usable, explained state is required")
    if kind in {"truncate_estimate", "corrupt_estimate"}:
        return Expectation(routes=["human_review"], error_state="extraction_failed", citation="C-03")
    if kind == "image_random_bytes":
        return Expectation(routes=["human_review"], error_state="low_quality", citation="C-03")
    if kind == "inflate_amount_x3":
        if decision == "not_covered":
            return Expectation(decision="not_covered", note="coverage rules precede fraud checks")
        if "C-03" in cites or (route == "human_review" and "C-01" in cites):
            return Expectation(routes=[route], note="evidence/period rule precedes fraud checks")
        return Expectation(routes=["fraud_review"], signal="amount_gap", citation="C-04")
    if kind in {"remove_policy_reference", "malformed_json"}:
        return Expectation(routes=["human_review"], error_state="invalid_input")
    raise ValueError(kind)


def _first(claim: dict[str, Any], suffixes: tuple[str, ...]) -> str | None:
    return next((a for a in claim.get("attachments", []) if a.lower().endswith(suffixes)), None)


def make_case(
    kind: str,
    base_set: str,
    claim_id: str,
    claims_path: Path,
    policies_path: Path,
    base_expected: dict[str, Any],
    work_dir: Path,
    rng: random.Random,
) -> PerturbationCase | None:
    """Build one perturbed case folder; None if the perturbation does not apply to this claim."""
    claim, policy = _load_base(claims_path, policies_path, claim_id)
    case_id = f"{claim_id}__{kind}"
    case_dir = work_dir / case_id
    if case_dir.exists():
        shutil.rmtree(case_dir)
    claim = _materialize(claim, claims_path.parent, case_dir)
    estimate = _first(claim, (".txt", ".pdf"))
    image = _first(claim, (".svg", ".jpg", ".jpeg", ".png"))
    new_date: date | None = None
    details = ""
    error = kind in {"truncate_estimate", "corrupt_estimate", "image_random_bytes", "remove_policy_reference"}

    if kind == "drop_attachment":
        target = estimate or image
        if target is None:
            return None
        claim["attachments"].remove(target)
        details = f"removed {Path(target).name}"
    elif kind.startswith("shift_date"):
        delta = 200 if kind.endswith("plus_200") else -200
        new_date = date.fromisoformat(claim["incident"]["date"]) + timedelta(days=delta)
        claim["incident"] = {**claim["incident"], "date": new_date.isoformat()}
        details = f"incident date -> {new_date.isoformat()}"
        error = new_date > EVAL_PROCESSING_DATE  # incident date in the future: invalid_input
    elif kind in {"truncate_estimate", "corrupt_estimate"}:
        if estimate is None:
            return None
        path = case_dir / estimate
        raw = path.read_bytes()
        if kind == "truncate_estimate":
            path.write_bytes(raw[: max(1, len(raw) // 5)])
            details = f"{path.name} truncated to {max(1, len(raw) // 5)} bytes"
        else:
            path.write_bytes(bytes(rng.randrange(256) for _ in range(len(raw))))
            details = f"{path.name} overwritten with random bytes"
    elif kind == "image_random_bytes":
        if image is None:
            return None
        path = case_dir / image
        path.write_bytes(bytes(rng.randrange(256) for _ in range(2048)))
        details = f"{path.name} replaced by random bytes"
    elif kind == "inflate_amount_x3":
        amount = claim.get("estimated_amount_eur")
        if not isinstance(amount, int | float):
            return None
        claim["estimated_amount_eur"] = round(amount * 3, 2)
        details = f"declared amount {amount} -> {claim['estimated_amount_eur']}"
    elif kind == "remove_policy_reference":
        claim.pop("policy_id", None)
        details = "policy_id removed"
    elif kind != "malformed_json":
        raise ValueError(kind)

    claims_text = json.dumps([claim], indent=2)
    if kind == "malformed_json":
        claims_text = claims_text[: len(claims_text) // 2]
        details = "claims.json truncated mid-document"
        error = True
    (case_dir / "claims.json").write_text(claims_text, encoding="utf-8")
    (case_dir / "policies.json").write_text(
        json.dumps([policy] if policy else [], indent=2), encoding="utf-8"
    )
    return PerturbationCase(
        case_id=case_id,
        kind=kind,
        base_set=base_set,
        base_claim_id=claim_id,
        claims_path=case_dir / "claims.json",
        claim_id=claim_id,
        expected=_expectations(kind, base_expected, policy, new_date),
        details=details,
        error_perturbation=error,
    )


def build_perturbations(
    work_dir: Path,
    hidden_dir: Path = HIDDEN_DIR,
    n_hidden: int = 10,
    seed: int = SEED,
    dev_ids: list[str] | None = None,
) -> list[PerturbationCase]:
    """Perturb the 4 dev claims and `n_hidden` seeded hidden claims with every applicable kind."""
    rng = random.Random(seed)
    work_dir.mkdir(parents=True, exist_ok=True)
    dev_expected = {e["claim_id"]: e for e in json.loads(SYNTHETIC_EXPECTED.read_text(encoding="utf-8"))}
    bases: list[tuple[str, str, Path, Path, dict[str, Any]]] = [
        ("dev", cid, SYNTHETIC_CLAIMS, SYNTHETIC_POLICIES, dev_expected[cid])
        for cid in (dev_ids if dev_ids is not None else sorted(dev_expected))
    ]
    if n_hidden and (hidden_dir / "expected.json").is_file():
        hidden_expected = {
            e["claim_id"]: e for e in json.loads((hidden_dir / "expected.json").read_text("utf-8"))
        }
        for cid in sorted(rng.sample(sorted(hidden_expected), k=min(n_hidden, len(hidden_expected)))):
            bases.append(
                (
                    "hidden",
                    cid,
                    hidden_dir / "claims.json",
                    hidden_dir / "policies.json",
                    hidden_expected[cid],
                )
            )
    cases = []
    for base_set, cid, claims_path, policies_path, expected in bases:
        for kind in KINDS:
            case = make_case(kind, base_set, cid, claims_path, policies_path, expected, work_dir, rng)
            if case is not None:
                cases.append(case)
    return cases


def unmet(exp: Expectation, decision: dict[str, Any]) -> list[str]:
    """What a decision misses of an expectation (route, decision, error state, citation, signal).

    Shared by the perturbation evaluation (check_case) and the audit page's degradation tiles.
    """
    reasons: list[str] = []
    route = decision.get("route")
    if exp.routes and route not in exp.routes:
        reasons.append(f"route {route} not in {exp.routes}")
    if exp.decision and decision.get("decision") != exp.decision:
        reasons.append(f"decision {decision.get('decision')} != {exp.decision}")
    if exp.error_state and exp.error_state not in decision.get("error_states", []):
        reasons.append(f"error state {exp.error_state} missing")
    if exp.citation and exp.citation not in decision.get("citations", []):
        reasons.append(f"citation {exp.citation} missing")
    if exp.signal and exp.signal not in {s.get("name") for s in decision.get("fraud_signals", [])}:
        reasons.append(f"signal {exp.signal} missing")
    return reasons


def check_case(
    case: PerturbationCase, decision: dict[str, Any] | None, trace: dict[str, Any], valid: bool
) -> dict[str, Any]:
    """Compare a run with the expectation; 'usable' and 'explained' are always required."""
    reasons: list[str] = []
    usable = decision is not None and valid
    if decision is None:
        reasons.append("no decision.json written")
        decision = {}
    elif not valid:
        reasons.append("decision has invalid citations")
    route = decision.get("route")
    explained = bool(decision.get("explanation")) and (
        route == "automatic"
        or bool(decision.get("error_states"))
        or any(c.startswith("C-") for c in decision.get("citations", []))
    )
    if case.error_perturbation and not trace.get("errors"):
        explained = False
        reasons.append("no error recorded in the trace")
    reasons += unmet(case.expected, decision)
    if not explained and "no error recorded in the trace" not in reasons:
        reasons.append("failure not explained")
    return {
        "case_id": case.case_id,
        "kind": case.kind,
        "base_set": case.base_set,
        "base_claim_id": case.base_claim_id,
        "details": case.details,
        "expected": {k: v for k, v in case.expected.__dict__.items() if v},
        "got": {
            "decision": decision.get("decision"),
            "route": route,
            "rule_fired": decision.get("rule_fired"),
            "error_states": decision.get("error_states", []),
        },
        "usable": usable,
        "explained": explained,
        "pass": usable and explained and not reasons,
        "reasons": reasons,
    }


def main() -> None:
    """Command-line entry point: write the perturbation cases to a folder."""
    import argparse

    ap = argparse.ArgumentParser(description="Write perturbed claim folders")
    ap.add_argument("--out", type=Path, required=True, help="work directory (never the data folder)")
    ap.add_argument("--n-hidden", type=int, default=10)
    args = ap.parse_args()
    cases = build_perturbations(args.out, n_hidden=args.n_hidden)
    for c in cases:
        print(f"{c.case_id:45s} {c.details}")
    print(f"{len(cases)} perturbed cases in {args.out}")


if __name__ == "__main__":
    main()
