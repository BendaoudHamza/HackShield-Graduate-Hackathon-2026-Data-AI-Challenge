"""Thread-safe in-memory RunStore and private per-run attachment sandbox (MVP).

Note: This MVP store is strictly in-memory and ephemeral. Restarting the API process
clears all stored run history and temporary uploaded attachment directories.
"""

from __future__ import annotations

import re
import shutil
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from vericlaim.api.models import (
    APIErrorResponse,
    AttachmentPublicMetadata,
    ClaimRunRecord,
    ClaimSummary,
    DashboardSummaryResponse,
    RunExecutionMetadata,
    RunStatus,
)
from vericlaim.schemas.claim import AttachmentRef, AttachmentType, NormalizedClaim

ALLOWED_UPLOAD_EXTENSIONS: tuple[str, ...] = (
    ".jpeg",
    ".jpg",
    ".pdf",
    ".png",
    ".svg",
    ".txt",
    ".webp",
)
ALLOWED_UPLOAD_EXTENSION_SET = frozenset(ALLOWED_UPLOAD_EXTENSIONS)

DEFAULT_MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MiB per file

_ATTACHMENT_ID_RE = re.compile(r"^att-[0-9a-f]{12}$")
_SAFE_DISPLAY_CHARS_RE = re.compile(r"[^A-Za-z0-9._ -]+")

# Safe preview MIME mapping: SVG and TXT are NEVER served as executable SVG/HTML.
_SAFE_PREVIEW_MIME: dict[str, tuple[str, bool]] = {
    ".txt": ("text/plain; charset=utf-8", False),
    ".svg": ("text/plain; charset=utf-8", True),  # Force attachment download / plain text; never executable inline SVG
    ".pdf": ("application/pdf", True),
    ".png": ("image/png", False),
    ".jpg": ("image/jpeg", False),
    ".jpeg": ("image/jpeg", False),
    ".webp": ("image/webp", False),
}


def sanitize_display_filename(raw_name: str | None, fallback: str) -> str:
    """Return a clean display filename stripped of directory components and control characters."""
    if not raw_name:
        return fallback
    # Strip both POSIX and Windows directory separators before taking basename.
    leaf = raw_name.replace("\\", "/").rsplit("/", maxsplit=1)[-1].strip()
    leaf = _SAFE_DISPLAY_CHARS_RE.sub("_", leaf).strip(" .")
    if not leaf or leaf in {".", ".."}:
        return fallback
    return leaf[:120]


def infer_upload_attachment_type(extension: str) -> AttachmentType:
    ext = extension.lower()
    if ext in {".svg", ".png", ".jpg", ".jpeg", ".webp"}:
        return "image"
    if ext in {".pdf", ".txt"}:
        return "pdf"
    return "unknown"


def is_valid_attachment_id(attachment_id: str) -> bool:
    return bool(_ATTACHMENT_ID_RE.fullmatch(attachment_id))


def build_claim_summary(claim: NormalizedClaim) -> ClaimSummary:
    return ClaimSummary(
        claim_id=claim.claim_id,
        policy_id=claim.policy.policy_id,
        incident_date=claim.incident.incident_date,
        incident_type=claim.incident.incident_type,
        location=claim.incident.location,
        description=claim.incident.description,
        declared_amount_eur=claim.declared_amount_eur,
        declared_at=claim.declared_at,
        reported_by=claim.reported_by,
        attachment_count=len(claim.attachments),
    )


@dataclass(frozen=True)
class StoredAttachmentHandle:
    """Private server-side handle mapping an attachment_id to its contained filesystem path."""

    attachment_id: str
    run_id: str
    display_name: str
    extension: str
    resolved_path: Path
    allowed_root: Path
    media_type: str
    force_download: bool
    exists: bool


class RunStore:
    """Thread-safe in-memory run registry and isolated temporary attachment manager."""

    def __init__(self, *, upload_root: Path | None = None) -> None:
        self._lock = threading.RLock()
        self._runs: dict[str, ClaimRunRecord] = {}
        self._run_order: list[str] = []
        self._attachments: dict[str, dict[str, StoredAttachmentHandle]] = {}
        self._run_temp_dirs: dict[str, Path] = {}
        if upload_root is not None:
            upload_root.mkdir(parents=True, exist_ok=True)
            self._upload_root = upload_root.resolve()
            self._owns_root = False
        else:
            self._upload_root = Path(tempfile.mkdtemp(prefix="vericlaim-api-uploads-")).resolve()
            self._owns_root = True

    @property
    def upload_root(self) -> Path:
        return self._upload_root

    def allocate_run_id(self) -> str:
        return f"run-{uuid4().hex[:12]}"

    def create_run_sandbox(self, run_id: str) -> Path:
        """Create an isolated per-run temporary directory under the store's upload root."""
        sandbox = (self._upload_root / run_id).resolve()
        if not sandbox.is_relative_to(self._upload_root):
            raise ValueError("Invalid run sandbox path.")
        sandbox.mkdir(parents=True, exist_ok=True)
        with self._lock:
            self._run_temp_dirs[run_id] = sandbox
        return sandbox

    def save_uploaded_file(
        self,
        *,
        run_id: str,
        sandbox: Path,
        original_filename: str | None,
        content: bytes,
        extension: str,
    ) -> tuple[AttachmentRef, AttachmentPublicMetadata, StoredAttachmentHandle]:
        """Persist an uploaded file under a server-generated name inside ``sandbox``."""
        ext = extension.lower()
        attachment_id = f"att-{uuid4().hex[:12]}"
        storage_name = f"{attachment_id}{ext}"
        target_path = (sandbox / storage_name).resolve()
        if not target_path.is_relative_to(sandbox.resolve()):
            raise ValueError("Upload target escapes per-run sandbox.")

        target_path.write_bytes(content)
        display_name = sanitize_display_filename(original_filename, fallback=storage_name)
        att_type = infer_upload_attachment_type(ext)
        media_type, force_download = _SAFE_PREVIEW_MIME.get(
            ext, ("application/octet-stream", True)
        )

        # Keep original_path as the sanitized display name (never a host absolute path!)
        att_ref = AttachmentRef(
            attachment_type=att_type,
            original_path=display_name,
            resolved_path=target_path,
            exists=True,
            filename=display_name,
        )
        public_meta = AttachmentPublicMetadata(
            attachment_id=attachment_id,
            display_name=display_name,
            attachment_type=att_type,
            extension=ext,
            size_bytes=len(content),
            exists=True,
            preview_url=f"/api/runs/{run_id}/attachments/{attachment_id}",
            preview_content_type=media_type,
        )
        handle = StoredAttachmentHandle(
            attachment_id=attachment_id,
            run_id=run_id,
            display_name=display_name,
            extension=ext,
            resolved_path=target_path,
            allowed_root=sandbox.resolve(),
            media_type=media_type,
            force_download=force_download,
            exists=True,
        )
        return att_ref, public_meta, handle

    def build_fixture_attachment_handles(
        self,
        *,
        run_id: str,
        claim: NormalizedClaim,
        allowed_root: Path,
    ) -> tuple[list[AttachmentPublicMetadata], list[StoredAttachmentHandle]]:
        """Register read-only fixture attachments under server-generated attachment IDs."""
        root_resolved = allowed_root.resolve()
        public_list: list[AttachmentPublicMetadata] = []
        handles: list[StoredAttachmentHandle] = []

        for att in claim.attachments:
            attachment_id = f"att-{uuid4().hex[:12]}"
            ext = att.resolved_path.suffix.lower()
            display_name = sanitize_display_filename(att.filename, fallback=f"{attachment_id}{ext}")
            resolved = att.resolved_path.resolve()
            contained = resolved.is_relative_to(root_resolved)
            exists_safe = bool(att.exists and contained and resolved.is_file())
            size_bytes = resolved.stat().st_size if exists_safe else None
            media_type, force_download = _SAFE_PREVIEW_MIME.get(
                ext, ("application/octet-stream", True)
            )
            can_preview = exists_safe and ext in _SAFE_PREVIEW_MIME

            public_list.append(
                AttachmentPublicMetadata(
                    attachment_id=attachment_id,
                    display_name=display_name,
                    attachment_type=att.attachment_type,
                    extension=ext,
                    size_bytes=size_bytes,
                    exists=exists_safe,
                    preview_url=(
                        f"/api/runs/{run_id}/attachments/{attachment_id}" if can_preview else None
                    ),
                    preview_content_type=media_type if can_preview else None,
                )
            )
            if can_preview:
                handles.append(
                    StoredAttachmentHandle(
                        attachment_id=attachment_id,
                        run_id=run_id,
                        display_name=display_name,
                        extension=ext,
                        resolved_path=resolved,
                        allowed_root=root_resolved,
                        media_type=media_type,
                        force_download=force_download,
                        exists=True,
                    )
                )

        return public_list, handles

    def create_run(
        self,
        *,
        run_id: str,
        claim: NormalizedClaim,
        execution_metadata: RunExecutionMetadata,
        attachments: list[AttachmentPublicMetadata],
        attachment_handles: list[StoredAttachmentHandle],
    ) -> ClaimRunRecord:
        now = datetime.now(timezone.utc)
        record = ClaimRunRecord(
            run_id=run_id,
            created_at=now,
            updated_at=now,
            status="pending",
            claim_id=claim.claim_id,
            claim_summary=build_claim_summary(claim),
            execution_metadata=execution_metadata,
            attachments=list(attachments),
            result=None,
            error=None,
        )
        with self._lock:
            self._runs[run_id] = record
            self._run_order.append(run_id)
            self._attachments[run_id] = {h.attachment_id: h for h in attachment_handles}
        return record

    def update_status(
        self,
        run_id: str,
        *,
        status: RunStatus,
        result: dict[str, Any] | None = None,
        error: APIErrorResponse | None = None,
    ) -> ClaimRunRecord | None:
        with self._lock:
            existing = self._runs.get(run_id)
            if existing is None:
                return None
            updated = existing.model_copy(
                update={
                    "status": status,
                    "updated_at": datetime.now(timezone.utc),
                    "result": result if result is not None else existing.result,
                    "error": error if error is not None else existing.error,
                }
            )
            self._runs[run_id] = updated
            return updated

    def get_run(self, run_id: str) -> ClaimRunRecord | None:
        with self._lock:
            return self._runs.get(run_id)

    def list_runs(self, *, limit: int = 50, offset: int = 0) -> tuple[list[ClaimRunRecord], int]:
        with self._lock:
            total = len(self._run_order)
            # Most recent runs first.
            ordered_ids = list(reversed(self._run_order))
            sliced = ordered_ids[offset : offset + limit]
            return [self._runs[rid] for rid in sliced], total

    def get_attachment(self, run_id: str, attachment_id: str) -> StoredAttachmentHandle | None:
        if not is_valid_attachment_id(attachment_id):
            return None
        with self._lock:
            run_atts = self._attachments.get(run_id)
            if run_atts is None:
                return None
            handle = run_atts.get(attachment_id)
            if handle is None or handle.run_id != run_id:
                return None
            return handle

    def compute_dashboard_summary(self) -> DashboardSummaryResponse:
        with self._lock:
            records = list(self._runs.values())

        status_counts: dict[str, int] = {"pending": 0, "running": 0, "completed": 0, "failed": 0}
        coverage_counts: dict[str, int] = {"covered": 0, "not_covered": 0, "undetermined": 0}
        fraud_counts: dict[str, int] = {"low": 0, "medium": 0, "high": 0, "unknown": 0}
        route_counts: dict[str, int] = {"automatic": 0, "human_review": 0, "fraud_review": 0}
        human_review_count = 0
        early_exit_used_count = 0

        for rec in records:
            status_counts[rec.status] = status_counts.get(rec.status, 0) + 1
            if rec.status == "completed" and rec.result is not None:
                fd = rec.result.get("final_decision") or {}
                cov = fd.get("coverage_decision")
                if isinstance(cov, str):
                    coverage_counts[cov] = coverage_counts.get(cov, 0) + 1
                fr = fd.get("fraud_risk")
                if isinstance(fr, str):
                    fraud_counts[fr] = fraud_counts.get(fr, 0) + 1
                rt = fd.get("final_route")
                if isinstance(rt, str):
                    route_counts[rt] = route_counts.get(rt, 0) + 1
                if rt in ("human_review", "fraud_review"):
                    human_review_count += 1
                if rec.result.get("early_exit_used") is True:
                    early_exit_used_count += 1

        return DashboardSummaryResponse(
            total_runs=len(records),
            status_counts=status_counts,
            coverage_counts=coverage_counts,
            fraud_risk_counts=fraud_counts,
            route_counts=route_counts,
            human_review_count=human_review_count,
            early_exit_used_count=early_exit_used_count,
        )

    def cleanup(self) -> None:
        """Remove temporary uploaded files managed by this ephemeral store."""
        with self._lock:
            temp_dirs = list(self._run_temp_dirs.values())
            self._run_temp_dirs.clear()
        for directory in temp_dirs:
            shutil.rmtree(directory, ignore_errors=True)
        if self._owns_root:
            shutil.rmtree(self._upload_root, ignore_errors=True)
