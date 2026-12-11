"""Idempotent importer for the four official VeriClaim synthetic cases.

The command is safe by default: without ``--apply`` it only performs GET
requests and reports the writes that would be required.  It never talks to
MongoDB directly.  All mutations go through the public FastAPI contract so
upload validation, optimistic locking and audit events remain authoritative.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol, Sequence

import httpx

from backend.api.schemas import CreateClaimRequest
from backend.multimodal.vision.svg import rasterize_svg, sanitize_svg


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_ROOT = ROOT / "data" / "synthetic-dataset"
DEFAULT_BASE_URL = "http://127.0.0.1:8000"


class ImportError(RuntimeError):
    """Raised when the API or the official dataset cannot be trusted."""


class ApiConflict(ImportError):
    """Raised for an expected HTTP 409 concurrency conflict."""


@dataclass(frozen=True, slots=True)
class ExpectedAttachment:
    filename: str
    source_path: Path
    source_size_bytes: int
    source_sha256: str
    stored_size_bytes: int
    stored_sha256: str
    stored_content_type: str
    content: bytes = field(repr=False)


@dataclass(frozen=True, slots=True)
class OfficialCase:
    claim_id: str
    payload: dict[str, Any]
    attachments: tuple[ExpectedAttachment, ...]
    expected: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ImportAction:
    kind: str
    claim_id: str
    detail: str
    write: bool = False


@dataclass(slots=True)
class CaseReport:
    claim_id: str
    status: str
    actions: list[ImportAction] = field(default_factory=list)
    official_match: bool | None = None
    official_errors: list[str] = field(default_factory=list)

    @property
    def planned_writes(self) -> int:
        return sum(action.write for action in self.actions)

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["planned_writes"] = self.planned_writes
        return result


@dataclass(slots=True)
class ImportReport:
    mode: str
    cases: list[CaseReport]

    @property
    def planned_writes(self) -> int:
        return sum(case.planned_writes for case in self.cases)

    @property
    def has_conflicts(self) -> bool:
        return any(case.status == "conflict" for case in self.cases)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "writes_executed": self.planned_writes if self.mode == "apply" else 0,
            "planned_writes": self.planned_writes,
            "has_conflicts": self.has_conflicts,
            "cases": [case.to_dict() for case in self.cases],
        }


class ImportApi(Protocol):
    def get_claim(self, claim_id: str) -> dict[str, Any] | None: ...

    def list_artifacts(self, claim_id: str) -> list[dict[str, Any]]: ...

    def get_decision(self, claim_id: str) -> dict[str, Any] | None: ...

    def get_fraud_assessment(self, claim_id: str) -> dict[str, Any] | None: ...

    def create_claim(self, payload: dict[str, Any]) -> dict[str, Any]: ...

    def upload_attachment(
        self, claim_id: str, filename: str, content: bytes
    ) -> dict[str, Any]: ...

    def process_claim(self, claim_id: str) -> dict[str, Any]: ...


class HttpImportApi:
    """Small synchronous client for the public VeriClaim API."""

    def __init__(self, base_url: str, timeout_seconds: float = 30.0) -> None:
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"), timeout=timeout_seconds
        )

    def __enter__(self) -> "HttpImportApi":
        return self

    def __exit__(self, *_: object) -> None:
        self._client.close()

    @staticmethod
    def _json(response: httpx.Response) -> dict[str, Any]:
        if response.status_code == 409:
            raise ApiConflict(
                f"API {response.request.method} {response.request.url.path} returned HTTP 409"
            )
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            detail = response.text[:500]
            raise ImportError(
                f"API {response.request.method} {response.request.url.path} "
                f"returned HTTP {response.status_code}: {detail}"
            ) from exc
        payload = response.json()
        if not isinstance(payload, dict):
            raise ImportError("API response must be a JSON object")
        return payload

    def _optional(self, path: str) -> dict[str, Any] | None:
        response = self._client.get(path)
        if response.status_code == 404:
            return None
        return self._json(response)

    def get_claim(self, claim_id: str) -> dict[str, Any] | None:
        return self._optional(f"/api/v1/claims/{claim_id}")

    def list_artifacts(self, claim_id: str) -> list[dict[str, Any]]:
        response = self._client.get(f"/api/v1/claims/{claim_id}/artifacts")
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise ImportError(
                f"Could not list artifacts for {claim_id}: HTTP {response.status_code}"
            ) from exc
        payload = response.json()
        if not isinstance(payload, list) or not all(
            isinstance(item, dict) for item in payload
        ):
            raise ImportError("Artifacts response must be a JSON array of objects")
        return payload

    def get_decision(self, claim_id: str) -> dict[str, Any] | None:
        return self._optional(f"/api/v1/claims/{claim_id}/decision")

    def get_fraud_assessment(self, claim_id: str) -> dict[str, Any] | None:
        return self._optional(f"/api/v1/claims/{claim_id}/fraud-assessment")

    def create_claim(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._json(self._client.post("/api/v1/claims", json=payload))

    def upload_attachment(
        self, claim_id: str, filename: str, content: bytes
    ) -> dict[str, Any]:
        return self._json(
            self._client.post(
                f"/api/v1/claims/{claim_id}/attachments",
                content=content,
                headers={
                    "content-type": "application/octet-stream",
                    "x-filename": filename,
                },
            )
        )

    def process_claim(self, claim_id: str) -> dict[str, Any]:
        return self._json(self._client.post(f"/api/v1/claims/{claim_id}/process"))


def _stored_representation(path: Path, content: bytes) -> tuple[bytes, str]:
    if path.suffix.lower() != ".svg":
        content_type = {
            ".txt": "text/plain",
            ".pdf": "application/pdf",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".wav": "audio/wav",
            ".mp3": "audio/mpeg",
            ".m4a": "audio/mp4",
        }.get(path.suffix.lower())
        if content_type is None:
            raise ImportError(f"Unsupported official attachment: {path.name}")
        return content, content_type

    sanitized, report = sanitize_svg(content.decode("utf-8"), strip_text=True)
    if report.security_violations:
        raise ImportError(f"Unsafe official SVG rejected: {path.name}")
    stored = rasterize_svg(sanitized)
    if not stored.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ImportError(f"SVG rasterization did not produce PNG: {path.name}")
    return stored, "image/png"


def load_official_cases(data_root: Path = DEFAULT_DATA_ROOT) -> list[OfficialCase]:
    data_root = data_root.resolve()
    allowed_root = data_root.parent.resolve()
    claims = json.loads((data_root / "claims.json").read_text(encoding="utf-8"))
    expected_by_id = {
        item["claim_id"]: item
        for item in json.loads(
            (data_root / "expected-results.json").read_text(encoding="utf-8")
        )
    }
    cases: list[OfficialCase] = []
    for raw_claim in claims:
        claim_id = str(raw_claim["claim_id"])
        form_data = {
            key: value
            for key, value in raw_claim.items()
            if key not in {"claim_id", "attachments"}
        }
        form_data["attachments"] = []
        payload = CreateClaimRequest(
            claim_id=claim_id, domain="auto", form_data=form_data
        ).model_dump(mode="json")

        attachments: list[ExpectedAttachment] = []
        for reference in raw_claim.get("attachments", []):
            source_path = (data_root / str(reference)).resolve()
            if not source_path.is_relative_to(allowed_root) or not source_path.is_file():
                raise ImportError(
                    f"Attachment reference escapes the official data root: {reference}"
                )
            if source_path.name != Path(str(reference)).name:
                raise ImportError(f"Unsafe attachment filename: {reference}")
            content = source_path.read_bytes()
            stored, content_type = _stored_representation(source_path, content)
            attachments.append(
                ExpectedAttachment(
                    filename=source_path.name,
                    source_path=source_path,
                    source_size_bytes=len(content),
                    source_sha256=hashlib.sha256(content).hexdigest(),
                    stored_size_bytes=len(stored),
                    stored_sha256=hashlib.sha256(stored).hexdigest(),
                    stored_content_type=content_type,
                    content=content,
                )
            )
        if claim_id not in expected_by_id:
            raise ImportError(f"Missing expected result for {claim_id}")
        cases.append(
            OfficialCase(
                claim_id=claim_id,
                payload=payload,
                attachments=tuple(attachments),
                expected=expected_by_id[claim_id],
            )
        )
    return cases


def verify_official_result(
    case: OfficialCase,
    decision: dict[str, Any] | None,
    fraud: dict[str, Any] | None,
) -> list[str]:
    errors: list[str] = []
    if decision is None:
        return ["decision is missing"]
    expected = case.expected
    if decision.get("decision") != expected["coverage_decision"]:
        errors.append(
            f"decision={decision.get('decision')!r}, expected={expected['coverage_decision']!r}"
        )
    if decision.get("route") != expected["route"]:
        errors.append(f"route={decision.get('route')!r}, expected={expected['route']!r}")
    missing_citations = set(expected["required_citations"]) - set(
        decision.get("citations", [])
    )
    if missing_citations:
        errors.append(f"missing citations: {sorted(missing_citations)}")
    if fraud is None:
        errors.append("fraud assessment is missing")
    elif fraud.get("risk_level") != expected["fraud_risk"]:
        errors.append(
            f"fraud risk={fraud.get('risk_level')!r}, expected={expected['fraud_risk']!r}"
        )
    if expected["fraud_risk"] == "unknown" and fraud is not None:
        if fraud.get("score") is not None:
            errors.append("unknown fraud risk must keep score=null")
    return errors


class OfficialCaseImporter:
    def __init__(self, api: ImportApi) -> None:
        self.api = api

    @staticmethod
    def _claim_matches(existing: dict[str, Any], case: OfficialCase) -> bool:
        return (
            existing.get("claim_id") == case.claim_id
            and existing.get("domain") == case.payload["domain"]
            and existing.get("form_data") == case.payload["form_data"]
        )

    @staticmethod
    def _artifact_matches(
        artifact: dict[str, Any], expected: ExpectedAttachment
    ) -> bool:
        return (
            artifact.get("filename") == expected.filename
            and artifact.get("sha256") == expected.stored_sha256
            and artifact.get("size_bytes") == expected.stored_size_bytes
            and artifact.get("content_type") == expected.stored_content_type
        )

    def run(self, cases: Sequence[OfficialCase], *, apply: bool = False) -> ImportReport:
        reports = [self._run_case(case, apply=apply) for case in cases]
        return ImportReport(mode="apply" if apply else "dry-run", cases=reports)

    def _run_case(self, case: OfficialCase, *, apply: bool) -> CaseReport:
        report = CaseReport(claim_id=case.claim_id, status="planned")
        existing = self.api.get_claim(case.claim_id)
        if existing is not None and not self._claim_matches(existing, case):
            report.status = "conflict"
            report.actions.append(
                ImportAction(
                    "conflict_claim_drift",
                    case.claim_id,
                    "existing claim differs from the official canonical form; no overwrite",
                )
            )
            return report

        if existing is None:
            report.actions.append(
                ImportAction("create_claim", case.claim_id, "official claim is absent", True)
            )
            artifacts: list[dict[str, Any]] = []
            decision = None
        else:
            report.actions.append(
                ImportAction(
                    "skip_existing_claim",
                    case.claim_id,
                    "canonical claim already exists",
                )
            )
            artifacts = self.api.list_artifacts(case.claim_id)
            decision = self.api.get_decision(case.claim_id)

        # A decision is immutable history. Do not attach or reprocess anything
        # once it exists, even if the stored artifacts are incomplete.
        if decision is not None:
            fraud = self.api.get_fraud_assessment(case.claim_id)
            errors = verify_official_result(case, decision, fraud)
            report.status = "protected"
            report.official_errors = errors
            report.official_match = not errors
            report.actions.append(
                ImportAction(
                    "skip_existing_decision",
                    case.claim_id,
                    "existing decision protects the dossier from mutation and reprocessing",
                )
            )
            return report

        by_filename: dict[str, list[dict[str, Any]]] = {}
        for artifact in artifacts:
            by_filename.setdefault(str(artifact.get("filename", "")), []).append(artifact)

        missing: list[ExpectedAttachment] = []
        for expected in case.attachments:
            candidates = by_filename.get(expected.filename, [])
            if len(candidates) > 1:
                report.status = "conflict"
                report.actions.append(
                    ImportAction(
                        "conflict_duplicate_attachment",
                        case.claim_id,
                        f"multiple stored artifacts use filename {expected.filename!r}",
                    )
                )
                continue
            if candidates and not self._artifact_matches(candidates[0], expected):
                report.status = "conflict"
                report.actions.append(
                    ImportAction(
                        "conflict_attachment_drift",
                        case.claim_id,
                        f"stored artifact {expected.filename!r} differs from official content",
                    )
                )
                continue
            if candidates:
                report.actions.append(
                    ImportAction(
                        "skip_identical_attachment",
                        case.claim_id,
                        f"artifact {expected.filename!r} is already identical",
                    )
                )
            else:
                missing.append(expected)
                report.actions.append(
                    ImportAction(
                        "upload_attachment",
                        case.claim_id,
                        f"artifact {expected.filename!r} is missing",
                        True,
                    )
                )

        if report.status == "conflict":
            return report
        existing_state = existing.get("state") if existing is not None else "created"
        if existing_state == "processing":
            report.status = "deferred"
            report.actions.append(
                ImportAction(
                    "skip_processing",
                    case.claim_id,
                    "claim is already processing; no concurrent run started",
                )
            )
            return report
        if existing_state != "created":
            report.status = "manual_recovery_required"
            report.actions.append(
                ImportAction(
                    "skip_unsafe_reprocessing",
                    case.claim_id,
                    f"claim state {existing_state!r} requires explicit operator recovery",
                )
            )
            return report

        report.actions.append(
            ImportAction(
                "process_claim",
                case.claim_id,
                "no existing decision; process after all artifacts are present",
                True,
            )
        )
        if not apply:
            return report

        if existing is None:
            try:
                self.api.create_claim(case.payload)
            except ApiConflict:
                concurrent = self.api.get_claim(case.claim_id)
                if concurrent is None or not self._claim_matches(concurrent, case):
                    raise ImportError(
                        f"Concurrent creation of {case.claim_id} did not produce the canonical claim"
                    )
        for attachment in missing:
            uploaded = self.api.upload_attachment(
                case.claim_id, attachment.filename, attachment.content
            )
            if not self._artifact_matches(uploaded, attachment):
                raise ImportError(
                    f"API stored an unexpected representation for {case.claim_id}/"
                    f"{attachment.filename}"
                )
        try:
            self.api.process_claim(case.claim_id)
        except ApiConflict:
            concurrent_decision = self.api.get_decision(case.claim_id)
            concurrent_claim = self.api.get_claim(case.claim_id)
            if concurrent_decision is not None:
                errors = verify_official_result(
                    case,
                    concurrent_decision,
                    self.api.get_fraud_assessment(case.claim_id),
                )
                report.status = "protected"
                report.official_errors = errors
                report.official_match = not errors
                return report
            if concurrent_claim is not None and concurrent_claim.get("state") == "processing":
                report.status = "deferred"
                return report
            raise
        errors = verify_official_result(
            case,
            self.api.get_decision(case.claim_id),
            self.api.get_fraud_assessment(case.claim_id),
        )
        report.status = "applied"
        report.official_errors = errors
        report.official_match = not errors
        return report


def verify_local_official_results(
    cases: Sequence[OfficialCase],
) -> dict[str, list[str]]:
    """Run the deterministic pipeline without persistence or paid providers."""

    from backend.core.synthetic_pipeline import run_official_cases

    actual = run_official_cases()
    errors_by_claim: dict[str, list[str]] = {}
    for case in cases:
        store, decision = actual[case.claim_id]
        fraud_risk = (
            "unknown"
            if decision.fraud_score is None
            else "high"
            if decision.fraud_score >= 0.7
            else "medium"
            if decision.fraud_score >= 0.3
            else "low"
        )
        errors = verify_official_result(
            case,
            decision.model_dump(mode="json"),
            {
                "risk_level": fraud_risk,
                "score": decision.fraud_score,
                "evidence_count": len(store.evidences),
            },
        )
        if errors:
            errors_by_claim[case.claim_id] = errors
    return errors_by_claim


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--data-root", type=Path, default=DEFAULT_DATA_ROOT)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="execute API writes (default is a read-only dry-run)",
    )
    parser.add_argument(
        "--skip-local-verification",
        action="store_true",
        help="skip the deterministic verification of official outcomes",
    )
    parser.add_argument("--json", action="store_true", help="emit JSON output")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cases = load_official_cases(args.data_root)
    local_errors = (
        {} if args.skip_local_verification else verify_local_official_results(cases)
    )
    with HttpImportApi(args.base_url) as api:
        report = OfficialCaseImporter(api).run(cases, apply=args.apply)
    output = report.to_dict()
    output["local_official_verification"] = {
        "passed": not local_errors,
        "errors": local_errors,
    }
    if args.json:
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print(
            f"mode={output['mode']} planned_writes={output['planned_writes']} "
            f"writes_executed={output['writes_executed']} "
            f"conflicts={output['has_conflicts']}"
        )
        for case in report.cases:
            kinds = ", ".join(action.kind for action in case.actions)
            print(f"{case.claim_id}: {case.status} [{kinds}]")
        print(
            "official_verification="
            + ("PASS" if not local_errors else f"FAIL {local_errors}")
        )
    return 2 if report.has_conflicts or local_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
