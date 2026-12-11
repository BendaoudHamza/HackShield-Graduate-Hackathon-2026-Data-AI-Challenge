"""The whole pipeline from the command line.

    uv run python -m vericlaim run                         # data/synthetic-dataset: load, every agent, decide
    uv run python -m vericlaim run ../data/other-dataset   # another folder with policies.json and claims.json
    uv run python -m vericlaim decide                      # decide every stored claim again from its records
    uv run python -m vericlaim decide --claim CLM-SYN-003
    uv run python -m vericlaim mock                        # writes data/mock-dataset/dev and holdout (spec 004)
    uv run python -m vericlaim eval data/mock-dataset/dev  # measure a set (on a vericlaim_eval* database)
    uv run python -m vericlaim eval-photos                 # damaged parts found on the pinned real photos

`run` writes one DecisionRecord per claim in results/<claim_id>.json and, when the folder has an
expected-results.json, compares each decision with it and exits with 1 if one differs.
"""

from __future__ import annotations

import argparse
import json
from functools import partial
from pathlib import Path

from sqlalchemy import select

from vericlaim import orchestrator
from vericlaim.config import get_settings
from vericlaim.db import ClaimRow, init_db, new_session
from vericlaim.models import DecisionRecord
from vericlaim.store import load_dataset


def _line(record: DecisionRecord) -> str:
    amount = f"{record.eligible_amount_eur:,.2f}" if record.eligible_amount_eur is not None else "-"
    return (f"{record.claim_id:<18} {record.rule:<5} {record.decision:<13} {record.route:<13} "
            f"{record.fraud_risk:<7} {record.fraud_score:<6} {record.confidence:<6} {amount:>10}  "
            f"{', '.join(c for c in record.citations if c.startswith('C-'))}")


HEADER = f"{'claim_id':<18} {'rule':<5} {'decision':<13} {'route':<13} {'risk':<7} {'score':<6} {'conf':<6} " \
         f"{'eligible':>10}  clauses"


def differences(record: DecisionRecord, expected: dict) -> list[str]:
    """What differs from one line of expected-results.json (decision, route, fraud risk, clause ids cited). A line
    without required_citations does not check the clauses (the plan's rule 6 only says "the clauses involved").
    """
    got = {"coverage_decision": record.decision, "route": record.route, "fraud_risk": record.fraud_risk,
           "required_citations": sorted(c for c in record.citations if c.startswith("C-"))}
    want = dict(expected)
    if "required_citations" in want:
        want["required_citations"] = sorted(want["required_citations"])
    return [f"{key}: expected {want[key]}, got {got[key]}" for key in got if key in want and got[key] != want[key]]


def run(dataset: Path, results: Path) -> int:
    settings = get_settings()
    init_db()
    expected_file = dataset / "expected-results.json"
    expected = {e["claim_id"]: e for e in json.loads(expected_file.read_text())} if expected_file.exists() else {}
    results.mkdir(parents=True, exist_ok=True)
    failed = 0
    with orchestrator.one_run_at_a_time, new_session() as session:
        rows = load_dataset(session, settings, dataset)
        models = orchestrator.default_models(settings)
        print(HEADER)
        for row in rows:
            record = orchestrator.safely(session, row.claim_id,
                                         partial(orchestrator.run_claim, session, row.claim_id, models, settings))
            if record is None:
                failed += 1
                print(f"{row.claim_id}  ERROR: no decision (the error is above, and in agent_runs)")
                continue
            (results / f"{record.claim_id}.json").write_text(record.model_dump_json(indent=2) + "\n")
            problems = differences(record, expected[record.claim_id]) if record.claim_id in expected else []
            failed += bool(problems)
            print(_line(record) + ("" if record.claim_id not in expected else "  ok" if not problems else "  DIFFERS"))
            for problem in problems:
                print(f"    ! {problem}")
        if models.documents is not None:
            models.documents.unload()
    print(f"{len(rows)} decision(s) written to {results}" + (f"; {len(expected) - failed}/{len(expected)} as expected"
                                                            if expected else ""))
    return 1 if failed else 0


def decide(claim_id: str | None) -> int:
    init_db()
    with new_session() as session:
        ids = [claim_id] if claim_id else list(session.scalars(
            select(ClaimRow.claim_id).order_by(ClaimRow.created_at, ClaimRow.claim_id)))
        if claim_id and session.get(ClaimRow, claim_id) is None:
            print(f"claim not found: {claim_id}")
            return 1
        print(HEADER)
        failed = 0
        for one in ids:
            record = orchestrator.safely(session, one, partial(orchestrator.decide_claim, session, one))
            failed += record is None
            print(_line(record) if record else f"{one}  ERROR: no decision (the error is above, and in agent_runs)")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(prog="python -m vericlaim", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", help="load a dataset folder, run every step, write the decisions")
    run_parser.add_argument("dataset", nargs="?", type=Path, default=settings.dataset_dir)
    run_parser.add_argument("--results", type=Path, default=settings.repo_root / "results")
    decide_parser = commands.add_parser("decide", help="decide the stored claims again from their records")
    decide_parser.add_argument("--claim", help="only this claim id")
    mock_parser = commands.add_parser("mock", help="write the mock dataset (dev and holdout) from its fixed seeds")
    mock_parser.add_argument("--out", type=Path, default=settings.repo_root / "data" / "mock-dataset")
    eval_parser = commands.add_parser("eval", help="run one set of the mock dataset with the real models and measure "
                                                   "it (empties a vericlaim_eval* database first)")
    eval_parser.add_argument("dataset", type=Path, help="e.g. data/mock-dataset/dev")
    eval_parser.add_argument("--without", choices=["documents", "images", "sides"],
                             help="run with that model switched off")
    commands.add_parser("eval-photos", help="count the damaged parts the image agent finds on data/car-damage-photos")
    args = parser.parse_args(argv)
    if args.command == "run":
        return run(args.dataset.resolve(), args.results.resolve())
    if args.command == "mock":
        from vericlaim import mock_data

        return mock_data.main(args.out.resolve())
    if args.command == "eval-photos":
        from vericlaim import photo_eval

        return photo_eval.main()
    if args.command == "eval":
        from vericlaim import evaluate

        return evaluate.main(args.dataset.resolve(), args.without)
    return decide(args.claim)


if __name__ == "__main__":
    raise SystemExit(main())
