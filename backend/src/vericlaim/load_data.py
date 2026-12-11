"""Load data/synthetic-dataset (policies.json, claims.json) into Postgres.

    uv run vericlaim-load            # create the tables and load (safe to run again)
    uv run vericlaim-load --reset    # drop the tables first

Claims already stored (sent from the portal) get their form, missing-document and policy records written again.
"""

from __future__ import annotations

import argparse

from sqlalchemy import select

from vericlaim.config import get_settings
from vericlaim.db import ClaimRow, init_db, new_session
from vericlaim.store import load_dataset, run_form_agent


def main(argv: list[str] | None = None) -> int:
    """The `vericlaim-load` command: create the tables, load the dataset, and print one line per claim with its
    step 1 result.
    """
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="drop and recreate the tables first")
    args = parser.parse_args(argv)
    init_db(reset=args.reset)
    with new_session() as session:
        rows = load_dataset(session, get_settings())
        loaded = [row.claim_id for row in rows]
        others = list(session.scalars(select(ClaimRow).where(ClaimRow.claim_id.not_in(loaded))))
        for claim in others:
            run_form_agent(session, claim)
    print(f"{'claim_id':<13} {'status':<13} {'error_state':<14} missing_documents")
    for row in rows:
        missing = ", ".join(row.missing_documents) or "-"
        print(f"{row.claim_id:<13} {row.status:<13} {row.error_state or '-':<14} {missing}")
        for issue in row.validation_errors:
            print(f"    ! {issue['field']}: {issue['message']}")
    if others:
        print(f"form and policy records written again for {len(others)} other stored claim(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
