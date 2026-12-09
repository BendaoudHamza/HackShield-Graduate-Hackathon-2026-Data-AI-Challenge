import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import JsonValue, field_serializer
from sqlalchemy.orm import Session

from ..db import Policy, session
from ..intake import MAX_FILE_BYTES, read_snapshot
from ..models import Evidence, EvidenceStore, Identifier, Model
from .coverage import Assessment, Scenario, assess, bound_policy, hypothetical_store
from .documents import Schedule
from .index import ingest
from .retrieval import Hit, attach, contract_evidence, retrieve

router = APIRouter(prefix="/api/v1", tags=["policy intelligence"])
Database = Annotated[Session, Depends(session)]


class IndexResult(Model):
    policy_id: Identifier
    created: bool
    clauses: int
    embedded: int
    embedding_calls: int


class PolicyReport(Model):
    policy_id: Identifier | None
    embedding_calls: int
    mode: Literal["keyword", "hybrid", "unavailable"]
    evidence_store: EvidenceStore

    @field_serializer("evidence_store", when_used="json")
    def serialize_store(self, store: EvidenceStore):
        return store.model_dump(mode="json", exclude_none=True)


class SearchReport(PolicyReport):
    clauses: list[Hit]


class CoverageReport(PolicyReport):
    simulation: bool
    assumptions: dict[str, JsonValue]
    assessment: Assessment


@router.post("/policies", response_model=IndexResult)
def index_policy(schedule: Annotated[str, Form()], contract: Annotated[UploadFile, File()], db: Database):
    filename = contract.filename or ""
    if not re.fullmatch(r"[\w .()-]{1,200}", filename):
        raise HTTPException(422, "invalid_contract_name")
    raw = contract.file.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        raise HTTPException(413, "contract_too_large")
    from ..uploads import validate_file
    media=(contract.content_type or "").partition(";")[0].lower()
    if media not in ({"application/pdf"} if filename.lower().endswith(".pdf") else {"text/plain","text/markdown"}):
        raise HTTPException(415,"media_type_mismatch")
    validate_file(filename,media,raw)
    try:
        return ingest(db, Schedule.model_validate_json(schedule), filename, raw)
    except FileExistsError:
        raise HTTPException(409, "policy_version_conflict") from None
    except ValueError:
        raise HTTPException(422, "invalid_contract_or_schedule") from None


def query_from(store):
    return " ".join(e.claim for e in store.evidences if e.source_type != "contract")[:6000] or "evidence requirement"


def policy_for(db, store):
    policy_id = bound_policy(store)
    policy = db.get(Policy, policy_id) if policy_id else None
    for obs in store.evidences:
        if obs.attributes.get("field") != "policy_clause" and "clause_id" not in obs.attributes:
            continue
        value = obs.attributes.get("value")
        if policy is None or not isinstance(value, dict) or value.get("policy_id") != policy_id:
            raise HTTPException(422, "citation_invalid")
        try:
            hit = Hit(clause_id=value.get("clause_id"), text=value.get("text"), source_ref=obs.source_ref, score=0)
            verified = contract_evidence(db, policy, hit)
            if (obs.source_type != "contract" or obs.claim not in {verified.claim, hit.text}
                    or value.get("contract_version") != policy.contract_version):
                raise ValueError("citation_invalid")
        except ValueError:
            raise HTTPException(422, "citation_invalid") from None
    return policy


@router.get("/claims/{claim_id}/clauses", response_model=SearchReport)
def find_clauses(claim_id: Identifier, db: Database, query: Annotated[str | None, Query(max_length=2000)] = None,
                 k: Annotated[int, Query(ge=1, le=50)] = 5):
    store = read_snapshot(claim_id, db)
    policy = policy_for(db, store)
    if policy is None:
        raise HTTPException(409, "applicable_policy_unresolved")
    hits, mode, calls = retrieve(db, policy, query or query_from(store), k)
    additions = [contract_evidence(db, policy, h) for h in hits]
    try:
        enriched = attach(store, additions)
    except ValueError:
        raise HTTPException(422, "citation_invalid") from None
    return {"policy_id": policy.policy_id, "mode": mode, "embedding_calls": calls,
            "clauses": hits, "evidence_store": enriched}


def coverage_report(claim_id, db, scenario, simulation):
    store = read_snapshot(claim_id, db)
    policy = policy_for(db, store)
    if policy is None:
        if not store.evidences:
            raise HTTPException(422, "missing_supporting_evidence")
        return {"policy_id": None, "simulation": simulation, "assumptions": scenario.model_dump(mode="json", exclude_unset=True),
                "assessment": {"decision": "undetermined", "route": "human_review", "reason": "Applicable policy unresolved.",
                               "citations": [e.evidence_id for e in store.evidences],
                               "applicable_clauses": [], "calculation": {}, "missing": ["applicable_policy"]},
                "evidence_store": store, "embedding_calls": 0, "mode": "unavailable"}
    try:
        working = hypothetical_store(store, scenario) if simulation else store
        hits, mode, calls = retrieve(db, policy, query_from(working), 5)
        refs = {}
        additions = []
        for hit in hits:
            evidence = contract_evidence(db, policy, hit)
            additions.append(evidence)
            refs[hit.clause_id] = evidence.evidence_id
        schedule = Schedule.model_validate(policy.schedule)
        schedule_entry = Evidence(evidence_id="ev-policy-schedule-" + policy.contract_version[:20],
                                  source_type="contract", source_ref=policy.policy_id + "#schedule",
                                  confidence=1, claim="Indexed policy schedule and effective dates.",
                                  attributes={"field": "coverage", "value": policy.schedule, "extraction_method": "schedule"})
        working = attach(working, [schedule_entry, *additions])
        assessment = assess(working, schedule, policy.rule_digest, refs, schedule_entry.evidence_id, scenario)
    except ValueError:
        raise HTTPException(422, "citation_invalid") from None
    return {"policy_id": policy.policy_id, "simulation": simulation, "assumptions": scenario.model_dump(mode="json", exclude_unset=True),
            "assessment": assessment, "evidence_store": working, "embedding_calls": calls, "mode": mode}


@router.get("/claims/{claim_id}/coverage", response_model=CoverageReport)
def coverage(claim_id: Identifier, db: Database):
    return coverage_report(claim_id, db, Scenario(), False)


@router.post("/claims/{claim_id}/simulate", response_model=CoverageReport)
def simulate(claim_id: Identifier, scenario: Scenario, db: Database):
    return coverage_report(claim_id, db, scenario, True)
