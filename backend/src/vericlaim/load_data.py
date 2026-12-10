"""Load data/synthetic-dataset (policies.json, claims.json) into Postgres.

    uv run vericlaim-load            # create the tables and load (safe to run again)
    uv run vericlaim-load --reset    # drop the tables first
"""

from __future__ import annotations

import argparse

from vericlaim.config import get_settings
from vericlaim.db import init_db, new_session
from vericlaim.store import load_dataset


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
    print(f"{'claim_id':<13} {'status':<13} {'error_state':<14} missing_documents")
    for row in rows:
        print(f"{row.claim_id:<13} {row.status:<13} {row.error_state or '-':<14} {', '.join(row.missing_documents) or '-'}")
        for issue in row.validation_errors:
            print(f"    ! {issue['field']}: {issue['message']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
