from __future__ import annotations

import hashlib
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock
from typing import Any

import httpx
import pytest

from scripts.import_official_cases import (
    ApiConflict,
    ExpectedAttachment,
    OfficialCase,
    OfficialCaseImporter,
    load_official_cases,
    verify_local_official_results,
)


class FakeImportApi:
    """In-memory API double. It never connects to MongoDB or the network."""

    def __init__(self, cases: list[OfficialCase]) -> None:
        self.cases = {case.claim_id: case for case in cases}
        self.claims: dict[str, dict[str, Any]] = {}
        self.artifacts: dict[str, list[dict[str, Any]]] = {}
        self.decisions: dict[str, dict[str, Any]] = {}
        self.fraud: dict[str, dict[str, Any]] = {}
        self.calls: list[tuple[str, str, str | None]] = []

    def seed_claim(self, case: OfficialCase, *, state: str = "created") -> None:
        self.claims[case.claim_id] = {
            **deepcopy(case.payload),
            "state": state,
            "attachment_ids": [],
        }

    @staticmethod
    def artifact_for(attachment: ExpectedAttachment) -> dict[str, Any]:
        return {
            "attachment_id": "att-fake",
            "claim_id": "unused",
            "filename": attachment.filename,
            "content_type": attachment.stored_content_type,
            "media_type": "image"
            if attachment.stored_content_type.startswith("image/")
            else "pdf",
            "size_bytes": attachment.stored_size_bytes,
            "sha256": attachment.stored_sha256,
        }

    def seed_artifact(self, claim_id: str, attachment: ExpectedAttachment) -> None:
        item = self.artifact_for(attachment)
        item["claim_id"] = claim_id
        item["attachment_id"] = f"att-{len(self.artifacts.get(claim_id, [])) + 1}"
        self.artifacts.setdefault(claim_id, []).append(item)

    def seed_decision(self, case: OfficialCase) -> None:
        self.decisions[case.claim_id] = {
            "claim_id": case.claim_id,
            "decision": case.expected["coverage_decision"],
            "route": case.expected["route"],
            "citations": case.expected["required_citations"],
        }
        score = {"unknown": None, "low": 0.1, "high": 0.95}[
            case.expected["fraud_risk"]
        ]
        self.fraud[case.claim_id] = {
            "claim_id": case.claim_id,
            "risk_level": case.expected["fraud_risk"],
            "score": score,
        }

    def get_claim(self, claim_id: str) -> dict[str, Any] | None:
        return deepcopy(self.claims.get(claim_id))

    def list_artifacts(self, claim_id: str) -> list[dict[str, Any]]:
        return deepcopy(self.artifacts.get(claim_id, []))

    def get_decision(self, claim_id: str) -> dict[str, Any] | None:
        return deepcopy(self.decisions.get(claim_id))

    def get_fraud_assessment(self, claim_id: str) -> dict[str, Any] | None:
        return deepcopy(self.fraud.get(claim_id))

    def create_claim(self, payload: dict[str, Any]) -> dict[str, Any]:
        claim_id = payload["claim_id"]
        assert claim_id not in self.claims
        self.calls.append(("create", claim_id, None))
        self.claims[claim_id] = {**deepcopy(payload), "state": "created"}
        return {"claim_id": claim_id, "state": "created"}

    def upload_attachment(
        self, claim_id: str, filename: str, content: bytes
    ) -> dict[str, Any]:
        self.calls.append(("upload", claim_id, filename))
        attachment = next(
            item for item in self.cases[claim_id].attachments if item.filename == filename
        )
        assert hashlib.sha256(content).hexdigest() == attachment.source_sha256
        item = self.artifact_for(attachment)
        item["claim_id"] = claim_id
        item["attachment_id"] = f"att-{len(self.artifacts.get(claim_id, [])) + 1}"
        self.artifacts.setdefault(claim_id, []).append(item)
        return deepcopy(item)

    def process_claim(self, claim_id: str) -> dict[str, Any]:
        self.calls.append(("process", claim_id, None))
        case = self.cases[claim_id]
        self.seed_decision(case)
        self.claims[claim_id]["state"] = {
            "automatic": "completed",
            "human_review": "needs_human_review",
            "fraud_review": "fraud_review",
        }[case.expected["route"]]
        return {"claim_id": claim_id, "state": self.claims[claim_id]["state"]}


@pytest.fixture(scope="module")
def official_cases() -> list[OfficialCase]:
    return load_official_cases()


def test_creates_all_four_official_claims_with_fake_api(
    official_cases: list[OfficialCase],
) -> None:
    api = FakeImportApi(official_cases)
    report = OfficialCaseImporter(api).run(official_cases, apply=True)

    assert len(api.claims) == 4
    assert sum(call[0] == "create" for call in api.calls) == 4
    assert sum(call[0] == "upload" for call in api.calls) == 6
    assert sum(call[0] == "process" for call in api.calls) == 4
    assert all(case.status == "applied" for case in report.cases)
    assert all(case.official_match for case in report.cases)


def test_detects_existing_claim_without_recreating_it(
    official_cases: list[OfficialCase],
) -> None:
    case = official_cases[0]
    api = FakeImportApi(official_cases)
    api.seed_claim(case)

    report = OfficialCaseImporter(api).run([case], apply=False)

    assert report.cases[0].actions[0].kind == "skip_existing_claim"
    assert not api.calls


def test_detects_identical_attachments(
    official_cases: list[OfficialCase],
) -> None:
    case = official_cases[0]
    api = FakeImportApi(official_cases)
    api.seed_claim(case)
    for attachment in case.attachments:
        api.seed_artifact(case.claim_id, attachment)

    report = OfficialCaseImporter(api).run([case], apply=False)

    kinds = [action.kind for action in report.cases[0].actions]
    assert kinds.count("skip_identical_attachment") == len(case.attachments)
    assert "upload_attachment" not in kinds
    assert not api.calls


def test_different_attachment_blocks_every_write(
    official_cases: list[OfficialCase],
) -> None:
    case = official_cases[0]
    api = FakeImportApi(official_cases)
    api.seed_claim(case)
    api.seed_artifact(case.claim_id, case.attachments[0])
    api.artifacts[case.claim_id][0]["sha256"] = "0" * 64

    report = OfficialCaseImporter(api).run([case], apply=True)

    assert report.has_conflicts
    assert report.cases[0].status == "conflict"
    assert any(
        action.kind == "conflict_attachment_drift"
        for action in report.cases[0].actions
    )
    assert not api.calls


def test_resumes_after_interruption_and_uploads_only_missing_attachment(
    official_cases: list[OfficialCase],
) -> None:
    case = official_cases[0]
    api = FakeImportApi(official_cases)
    api.seed_claim(case)
    api.seed_artifact(case.claim_id, case.attachments[0])

    report = OfficialCaseImporter(api).run([case], apply=True)

    assert [(kind, filename) for kind, _, filename in api.calls] == [
        ("upload", case.attachments[1].filename),
        ("process", None),
    ]
    assert report.cases[0].official_match is True


def test_second_run_does_not_duplicate_claim_attachment_or_decision(
    official_cases: list[OfficialCase],
) -> None:
    case = official_cases[0]
    api = FakeImportApi(official_cases)
    importer = OfficialCaseImporter(api)

    importer.run([case], apply=True)
    calls_after_first_run = list(api.calls)
    artifact_count = len(api.artifacts[case.claim_id])
    second = importer.run([case], apply=True)

    assert api.calls == calls_after_first_run
    assert len(api.artifacts[case.claim_id]) == artifact_count
    assert second.cases[0].status == "protected"


def test_existing_decision_prevents_missing_uploads_and_reprocessing(
    official_cases: list[OfficialCase],
) -> None:
    case = official_cases[1]
    api = FakeImportApi(official_cases)
    api.seed_claim(case, state="needs_human_review")
    api.seed_decision(case)

    report = OfficialCaseImporter(api).run([case], apply=True)

    assert report.cases[0].status == "protected"
    assert report.cases[0].official_match is True
    assert [action.kind for action in report.cases[0].actions] == [
        "skip_existing_claim",
        "skip_existing_decision",
    ]
    assert not api.calls


def test_dry_run_never_calls_mutating_api(
    official_cases: list[OfficialCase],
) -> None:
    api = FakeImportApi(official_cases)

    report = OfficialCaseImporter(api).run(official_cases, apply=False)

    assert report.mode == "dry-run"
    assert report.planned_writes == 14
    assert not api.calls


def test_official_deterministic_results_match_reference(
    official_cases: list[OfficialCase],
) -> None:
    assert verify_local_official_results(official_cases) == {}

    # Explicitly protect the produced outcomes, not merely the label file.
    from backend.core.synthetic_pipeline import run_official_cases

    actual = run_official_cases()
    decisions = {claim_id: result for claim_id, (_, result) in actual.items()}
    assert decisions["CLM-SYN-001"].decision.value == "covered"
    assert decisions["CLM-SYN-001"].route.value == "automatic"
    assert decisions["CLM-SYN-001"].eligible_amount_eur == 1550
    assert decisions["CLM-SYN-002"].decision.value == "undetermined"
    assert decisions["CLM-SYN-002"].route.value == "human_review"
    assert decisions["CLM-SYN-002"].fraud_score is None
    assert decisions["CLM-SYN-003"].decision.value == "undetermined"
    assert decisions["CLM-SYN-003"].route.value == "fraud_review"
    assert decisions["CLM-SYN-004"].decision.value == "not_covered"
    assert decisions["CLM-SYN-004"].route.value == "automatic"


def test_two_concurrent_importers_do_not_duplicate_attachments_or_processing(
    official_cases: list[OfficialCase],
) -> None:
    case = official_cases[0]

    class ConcurrentApi(FakeImportApi):
        def __init__(self, cases):
            super().__init__(cases)
            self.artifact_barrier = Barrier(2)
            self.decision_barrier = Barrier(2)
            self.lock = Lock()

        def list_artifacts(self, claim_id):
            snapshot = super().list_artifacts(claim_id)
            self.artifact_barrier.wait(timeout=5)
            return snapshot

        def get_decision(self, claim_id):
            snapshot = super().get_decision(claim_id)
            if snapshot is None:
                self.decision_barrier.wait(timeout=5)
            return snapshot

        def upload_attachment(self, claim_id, filename, content):
            attachment = next(
                item for item in self.cases[claim_id].attachments if item.filename == filename
            )
            with self.lock:
                existing = next(
                    (
                        item
                        for item in self.artifacts.get(claim_id, [])
                        if item["filename"] == filename
                        and item["sha256"] == attachment.stored_sha256
                    ),
                    None,
                )
                if existing is not None:
                    return deepcopy(existing)
                return super().upload_attachment(claim_id, filename, content)

        def process_claim(self, claim_id):
            with self.lock:
                if self.claims[claim_id]["state"] != "created":
                    raise ApiConflict("concurrent process")
                return super().process_claim(claim_id)

    api = ConcurrentApi(official_cases)
    api.seed_claim(case)
    with ThreadPoolExecutor(max_workers=2) as pool:
        reports = list(
            pool.map(
                lambda _: OfficialCaseImporter(api).run([case], apply=True),
                range(2),
            )
        )

    assert len(api.artifacts[case.claim_id]) == len(case.attachments)
    assert sum(call[0] == "upload" for call in api.calls) == len(case.attachments)
    assert sum(call[0] == "process" for call in api.calls) == 1
    assert {report.cases[0].status for report in reports} <= {"applied", "protected"}


def test_lost_process_response_defers_without_second_processing(
    official_cases: list[OfficialCase],
) -> None:
    case = official_cases[0]

    class LostResponseApi(FakeImportApi):
        def process_claim(self, claim_id):
            self.calls.append(("process-accepted", claim_id, None))
            self.claims[claim_id]["state"] = "processing"
            raise httpx.ReadTimeout("response lost after backend acceptance")

    api = LostResponseApi(official_cases)
    api.seed_claim(case)
    for attachment in case.attachments:
        api.seed_artifact(case.claim_id, attachment)
    with pytest.raises(httpx.ReadTimeout):
        OfficialCaseImporter(api).run([case], apply=True)

    resumed = OfficialCaseImporter(api).run([case], apply=True)
    assert resumed.cases[0].status == "deferred"
    assert sum(call[0].startswith("process") for call in api.calls) == 1


def test_failed_claim_requires_manual_recovery(
    official_cases: list[OfficialCase],
) -> None:
    case = official_cases[0]
    api = FakeImportApi(official_cases)
    api.seed_claim(case, state="failed")
    for attachment in case.attachments:
        api.seed_artifact(case.claim_id, attachment)

    report = OfficialCaseImporter(api).run([case], apply=True)

    assert report.cases[0].status == "manual_recovery_required"
    assert report.cases[0].actions[-1].kind == "skip_unsafe_reprocessing"
    assert not api.calls
