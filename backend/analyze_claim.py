"""Extract traceable evidence from a local or Supabase claim without making a decision."""

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID
from zipfile import BadZipFile

from .claim_reader import ClaimError, read_supabase, read_zip
from .document_fields import DOCUMENT_CATEGORIES
from .supabase_client import SupabaseError, SupabaseWorker
from .evidence import add_damage_observations, extract_case_evidence, official_evidence_store


def _write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=True, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def _resolve_case(data_dir: Path, archive: Path | None, claim_id: str | None) -> Path:
    if archive is not None:
        case = read_zip(archive)
        key = str(UUID(case.manifest["claim_uuid"]))
        case_folder = data_dir / key
        if not case_folder.exists():
            data_dir.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(prefix=".incoming-case-", dir=data_dir) as temporary:
                incoming = Path(temporary) / key
                incoming.mkdir()
                shutil.copyfile(archive, incoming / "claim.zip")
                archived = read_zip(incoming / "claim.zip")
                if archived != case:
                    raise ClaimError("The source case changed during import.")
                # Keep files directly inspectable without extracting user-supplied archive paths.
                if archived.attachments:
                    (incoming / "attachments").mkdir()
                for attachment in archived.attachments:
                    item = attachment.metadata
                    filename = f"{UUID(item['attachment_id'])}.{item['file_extension']}"
                    (incoming / "attachments" / filename).write_bytes(attachment.data)
                if archived.policy_contract:
                    (incoming / "catalog").mkdir()
                    suffix = Path(archived.policy_contract.metadata["filename"]).suffix.lower()
                    (incoming / "catalog" / f"policy-contract{suffix}").write_bytes(archived.policy_contract.data)
                _write_json(incoming / "claim.json", archived.manifest)
                try:
                    incoming.rename(case_folder)
                except OSError:
                    if not case_folder.exists():
                        raise
        saved = case_folder / "claim.zip"
        if read_zip(saved) != case:
            raise ClaimError("This claim UUID is already archived with different content.")
        return saved

    try:
        key = str(UUID(claim_id or ""))
    except ValueError:
        matches = [entry for entry in data_dir.glob("*/claim.zip")
                   if read_zip(entry).manifest["claim_id"] == claim_id]
        if len(matches) != 1:
            raise ClaimError("Use the UUID when a claim reference is unavailable or ambiguous.")
        return matches[0]
    return data_dir / key / "claim.zip"


def _supabase_worker() -> SupabaseWorker:
    from dotenv import dotenv_values

    root = Path(__file__).resolve().parents[1]
    options = dotenv_values(root / ".env", interpolate=False)
    frontend = dotenv_values(root / "frontend/.env.local", interpolate=False)
    url = (
        os.environ.get("SUPABASE_URL") or options.get("SUPABASE_URL")
        or os.environ.get("VITE_SUPABASE_URL") or frontend.get("VITE_SUPABASE_URL")
    )
    key = (
        os.environ.get("SUPABASE_SECRET_KEY") or options.get("SUPABASE_SECRET_KEY")
        or os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or options.get("SUPABASE_SERVICE_ROLE_KEY")
    )
    if not url or not key:
        raise ClaimError("Set SUPABASE_URL and the server-only SUPABASE_SECRET_KEY in the repository root .env.")
    return SupabaseWorker(url, key)


def _save_run(runs: Path, run: dict, compatible: dict) -> Path:
    runs.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".pending-run-", dir=runs) as temporary:
        pending = Path(temporary) / run["run_id"]
        pending.mkdir()
        _write_json(pending / "run.json", run)
        _write_json(pending / "evidence-store.json", compatible)
        report = runs / run["run_id"]
        pending.rename(report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--zip", type=Path, help="Portable ZIP exported from the browser")
    source.add_argument("--claim-id", help="Reopen a local case by unique reference or internal UUID")
    source.add_argument("--supabase-claim-id", help="Extract and save observations for a submitted Supabase claim UUID")
    source.add_argument("--publish-run", type=Path, help="Retry saving an already extracted Supabase run")
    parser.add_argument("--data-dir", type=Path, default=Path("data/raw/vericlaim"))
    parser.add_argument("--ocr-engine", choices=("paddle", "windows"), default="paddle")
    parser.add_argument("--damage-json", type=Path, help="Normalized detections for a locally archived case")
    parser.add_argument(
        "--vision",
        action="store_true",
        help="Enable vehicle damage and authenticity analysis"
    )
    args = parser.parse_args()

    if args.vision and (args.damage_json or args.publish_run):
        parser.error("--vision cannot be combined with these options")
    if (args.supabase_claim_id or args.publish_run) and args.damage_json:
        parser.error("--damage-json requires a local case")
    try:
        if args.publish_run:
            run = json.loads(args.publish_run.read_text(encoding="utf-8"))
            official_evidence_store(run)
            _supabase_worker().publish_evidence(run)
            print("Saved EvidenceStore run " + run["run_id"] + " to Supabase.")
            return 0
        worker = _supabase_worker() if args.supabase_claim_id else None
        if worker:
            case = read_supabase(
                worker, args.supabase_claim_id, attachment_categories=(
                    DOCUMENT_CATEGORIES | {"vehicle_photo"}
                    if args.vision else DOCUMENT_CATEGORIES
                ), allow_partial=True,
            )
            runs = args.data_dir / str(UUID(case.manifest["claim_uuid"])) / "runs"
        else:
            saved = _resolve_case(args.data_dir, args.zip, args.claim_id)
            case = read_zip(saved)
            runs = saved.parent / "runs"
        run = extract_case_evidence(case, ocr_engine=args.ocr_engine)
        if args.damage_json:
            detections = json.loads(args.damage_json.read_text(encoding="utf-8"))
            if not isinstance(detections, list):
                raise ValueError("Vehicle detections must be a JSON array.")
            add_damage_observations(run, case, detections)
        if args.vision:
            from .vehicle_analyzer import add_vehicle_evidence
            from .image_authenticity import add_authenticity_evidence

            print("Running vehicle damage analysis...", file=sys.stderr)
            add_vehicle_evidence(run, case)

            print("Running image authenticity analysis...", file=sys.stderr)
            add_authenticity_evidence(run, case)

        report = _save_run(runs, run, official_evidence_store(run))
        if worker:
            try:
                worker.publish_evidence(run)
            except SupabaseError as error:
                raise ClaimError(f"{error} The validated run is saved at {report / 'run.json'} for retry.") from error
        print(json.dumps({
            "claim_id": run["claim_id"], "claim_uuid": run["claim_uuid"],
            "attachments": [{
                "filename": evidence.metadata["filename"], "category": evidence.metadata["category"],
                "mime_type": evidence.metadata["mime_type"], "sha256_verified": evidence.sha256_verified,
            } for evidence in case.attachments],
            "supabase_saved": bool(worker),
            "run": str(report / "run.json"), "evidence_store": str(report / "evidence-store.json"),
            "observations": [{"field": record["field"], "value": record["value"],
                              "source": record["source_ref"], "location": record["location"]}
                             for record in run["evidence"]],
            "issues": run["issues"],
        }, indent=2, ensure_ascii=True))
    except (BadZipFile, OSError, ValueError, KeyError, TypeError, SupabaseError, ImportError) as error:
        print(f"Could not extract or save the claim evidence: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
