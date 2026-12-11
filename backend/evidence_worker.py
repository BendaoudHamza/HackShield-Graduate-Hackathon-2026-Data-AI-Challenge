"""Process the document-extraction jobs created by the Supabase Submit transaction."""

import argparse
import sys
import time
from uuid import UUID

from .claim_reader import ClaimError, read_supabase
from .document_fields import DOCUMENT_CATEGORIES
from .evidence import extract_case_evidence, official_evidence_store
from .supabase_client import SupabaseError, SupabaseWorker


def process_next(worker: SupabaseWorker, *, claim_id: str | None = None,
                 ocr_engine: str = "paddle") -> dict | None:
    job = worker.take_evidence_job(str(UUID(claim_id)) if claim_id else None)
    if not job:
        return None
    claim_uuid, token = job["claim_id"], job["lease_token"]
    try:
        case = read_supabase(
            worker, claim_uuid, attachment_categories=DOCUMENT_CATEGORIES, allow_partial=True,
        )
        run = extract_case_evidence(case, ocr_engine=ocr_engine)
        run["run_id"] = job["run_id"]
        official_evidence_store(run)
        try:
            return worker.complete_evidence_job(token, run)
        except SupabaseError:
            # Completion plus the evidence write is one idempotent SQL transaction.
            return worker.complete_evidence_job(token, run)
    except Exception:
        try:
            worker.fail_evidence_job(claim_uuid, token)
        except SupabaseError:
            print("Unable to release the extraction lease. The queue will recover it.", file=sys.stderr)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--claim-id", help="Optional internal UUID for one queued claim")
    parser.add_argument("--ocr-engine", choices=("paddle", "windows"), default="paddle")
    args = parser.parse_args()
    if args.claim_id and not args.once:
        parser.error("--claim-id requires --once")
    try:
        worker = SupabaseWorker.from_environment()
    except (SupabaseError, ImportError) as error:
        print(f"Evidence worker could not start: {error}", file=sys.stderr)
        return 1
    try:
        while True:
            try:
                run = process_next(worker, claim_id=args.claim_id, ocr_engine=args.ocr_engine)
                if run:
                    print(f"Verified {len(run['evidence'])} observations for {run['claim_id']} "
                          f"(run {run['run_id']}, {len(run['issues'])} issues).", flush=True)
                elif args.once:
                    print("No queued extraction.")
            except (SupabaseError, ClaimError, ValueError, KeyError, RuntimeError, OSError) as error:
                print(f"Extraction job did not finish ({type(error).__name__}).", file=sys.stderr)
                if isinstance(error, SupabaseError):
                    print(str(error), file=sys.stderr)
                if args.once:
                    return 1
                run = None
            if args.once:
                return 0
            if run is None:
                time.sleep(2)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
