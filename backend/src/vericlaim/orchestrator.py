"""The coordinator (ARCHITECTURE.md: "le coordinateur est du code"): a fixed list of steps for one claim, from the
stored files to the decision. A failing agent never stops it: its failure becomes an error record, and rule 4 of the
arbiter sends the claim to a person.

    saved claim (form agent) -> image agent -> document agent -> audio agent -> side reader -> fraud + consistency
                                                                                                    -> policy RAG
                                (only when step 1 passed)                    -> arbiter -> citation check -> decisions
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache, partial
from typing import Any, Literal, TypeVar

from sqlalchemy import func, select
from sqlalchemy.orm import Session

import vericlaim.documents as documents
import vericlaim.letter as letter
import vericlaim.policy_rag as policy_rag
import vericlaim.tracing as tracing
from vericlaim.agents.audio_agent import AUDIO_AGENT, QwenTranscriber, Transcriber, run_audio_agent, voice_path
from vericlaim.agents.detector import DamageDetector, YoloDamageDetector
from vericlaim.agents.image_agent import AgentConfig
from vericlaim.agents.panels import PanelLocator, YoloPanelLocator
from vericlaim.agents.side_reader import SIDE_AGENT, OllamaSideModel, SideModel, run_side_reader
from vericlaim.agents.statement_reader import OllamaStatementReader, StatementReader
from vericlaim.analyse import IMAGE_AGENT, run_image_agent
from vericlaim.arbiter import decide
from vericlaim.citations import checked
from vericlaim.config import Settings, get_settings
from vericlaim.consistency import audit_consistency
from vericlaim.db import AgentRunRow, ClaimRow, ClauseRow, DecisionRow, PolicyRow, new_session
from vericlaim.evidence import Evidence
from vericlaim.evidence_store import load_agent_result, load_evidences, save_agent_result
from vericlaim.fraud import assess_fraud
from vericlaim.models import DecisionRecord, EvidenceStore
from vericlaim.notify import deliver

one_run_at_a_time = threading.Lock()  # the models are shared: pipelines and re-runs wait for each other
log = logging.getLogger(__name__)
DECISION_STEP = "decision"  # the agent name of a failed decision in agent_runs
# The Langfuse type of each agent's step: the two that ask a language model are generations; the others are agents.
TRACE_TYPES = {documents.DOCUMENT_AGENT: "generation", SIDE_AGENT: "generation", AUDIO_AGENT: "generation"}
T = TypeVar("T")


@dataclass
class Models:
    """The models the agents use. A missing one means its agent is not run."""

    detector: DamageDetector | None = None
    locator: PanelLocator | None = None
    documents: documents.ModelClient | None = None
    search: policy_rag.Search | None = None  # the policy search's models (spec 005); none: what the settings say
    sides: SideModel | None = None
    audio: Transcriber | None = None  # the voice statement's speech-to-text
    statement: StatementReader | None = None  # the facts of the transcript (date, place, damage...)

    def unload(self) -> None:
        """Free the memory of the models that are loaded per run (documents in Ollama, the speech model)."""
        for model in (self.documents, self.audio, self.statement):
            if model is not None and hasattr(model, "unload"):
                model.unload()


@lru_cache
def speech_model() -> QwenTranscriber:
    """The speech model, created once; it loads its weights on first use and frees them with unload()."""
    return QwenTranscriber(get_settings())


@lru_cache
def image_models() -> tuple[YoloDamageDetector, YoloPanelLocator]:
    """The damage and parts models, created once and kept loaded between claims."""
    settings = get_settings()
    return YoloDamageDetector(settings.damage_model_path), YoloPanelLocator(settings.panel_model_path)


def default_models(settings: Settings, images: bool = True, read_documents: bool = True,
                   read_sides: bool = True, transcribe: bool | None = None) -> Models:
    """The real models: YOLO damage + parts models, NuExtract3 and the side reader through Ollama, Qwen3-ASR."""
    detector, locator = image_models() if images else (None, None)
    transcribe = settings.transcribe_voice if transcribe is None else transcribe
    return Models(detector, locator, documents.OllamaClient(settings) if read_documents else None,
                  search=policy_rag.configured_search(settings),
                  sides=OllamaSideModel(settings) if read_sides and settings.side_model else None,
                  audio=speech_model() if transcribe else None,
                  statement=statement_reader(settings) if transcribe else None)


def statement_reader(settings: Settings) -> OllamaStatementReader | None:
    """The reader of the transcript's facts, when VERICLAIM_READ_STATEMENT is on."""
    return OllamaStatementReader(settings) if settings.read_statement else None


# --------------------------------------------------------------------------- the decision


def build_store(session: Session, claim_id: str) -> EvidenceStore:
    """The claim's EvidenceStore: every record the agents wrote, and what the fraud and consistency rules find."""
    evidences = load_evidences(session, claim_id)
    return EvidenceStore(claim_id=claim_id, evidences=evidences, fraud=assess_fraud(evidences),
                         consistency=audit_consistency(evidences))


def contract_clauses(session: Session, claim: ClaimRow) -> tuple[int | None, set[str]]:
    """The general conditions version of the claim's policy (the latest one when there is no policy) and its
    clause ids.
    """
    policy = session.get(PolicyRow, claim.policy_id) if claim.policy_id else None
    version = policy.contract_version if policy else session.scalar(select(func.max(ClauseRow.version)))
    return version, set(session.scalars(select(ClauseRow.clause_id).where(ClauseRow.version == version)))


def decide_claim(session: Session, claim_id: str, search: policy_rag.Search | None = None) -> DecisionRecord:
    """Search the clauses the claim needs (policy RAG), decide it from its stored records, check the citations, and
    store the decision with its store. Without `search`, the search the settings ask for (keywords by default).
    """
    claim = session.get(ClaimRow, claim_id)
    if claim is None:
        raise KeyError(claim_id)
    with tracing.step(claim_id, DECISION_STEP, "chain", flush=True) as trace:
        policy_rag.run_policy_rag(session, claim_id, build_store(session, claim_id),
                                  search or policy_rag.configured_search(get_settings()))
        store = build_store(session, claim_id)
        version, clause_ids = contract_clauses(session, claim)
        record = checked(decide(store, clause_ids, version), store, clause_ids)
        row = DecisionRow(claim_id=claim_id, decision=record.decision, route=record.route,
                          fraud_risk=record.fraud_risk, rule=record.rule, record=record.model_dump(mode="json"),
                          store=store.model_dump(mode="json"))
        session.add(row)
        session.flush()
        email_id = letter.after_decision(session, row)  # an automatic acceptance is sent; a refusal is drafted
        session.commit()
        trace.finish(lambda: decision_trace(store, record, version))
    if email_id is not None:
        deliver(email_id)
    return record


def decision_trace(store: EvidenceStore, record: DecisionRecord, version: int | None) -> dict[str, Any]:
    """The decision step in Langfuse: what the arbiter read (record ids, fraud, consistency) and what it decided."""
    return {"input": {"records": [e.evidence_id for e in store.evidences],
                      "fraud": store.fraud.model_dump(mode="json"),
                      "consistency": store.consistency.model_dump(mode="json")},
            "output": record.model_dump(mode="json"),
            "metadata": {"rule": record.rule, "contract_version": version}}


def latest_decision(session: Session, claim_id: str) -> DecisionRow | None:
    return session.scalar(select(DecisionRow).where(DecisionRow.claim_id == claim_id)
                          .order_by(DecisionRow.decision_id.desc()).limit(1))


# --------------------------------------------------------------------------- the steps


def guarded(session: Session, claim_id: str, agent: str, source: Literal["form", "image", "pdf", "audio"],
            step: Callable[[], object]) -> None:
    """Run one agent. If it raises, its records become one error record (extraction_failed) and the run is logged as
    an error, so the next steps go on and the arbiter sends the claim to a person. The run is one step of the claim's
    Langfuse trace when tracing is on.
    """
    with tracing.step(claim_id, agent, TRACE_TYPES.get(agent, "agent")) as trace:
        try:
            step()
        except Exception as exc:  # noqa: BLE001 - a failing agent never stops the pipeline (plan, data flow rule 5)
            session.rollback()
            reason = f"{type(exc).__name__}: {exc}"
            failed = Evidence(evidence_id=f"ev-{source}-agent-failed", source_type=source, confidence=0.0,
                              claim=f"The {agent.replace('_', ' ')} stopped with an error: {reason}",
                              attributes={"error_state": "extraction_failed", "error": reason})
            save_agent_result(session, claim_id, agent, [failed], [reason], model=None)
        trace.finish(lambda: agent_trace(session, claim_id, agent, source))


def agent_trace(session: Session, claim_id: str, agent: str,
                source: Literal["form", "image", "pdf", "audio"]) -> dict[str, Any]:
    """An agent's step in Langfuse: what it read (the description, or the claim's files) and its latest run with the
    records it wrote.
    """
    claim = session.get(ClaimRow, claim_id)
    run, records = load_agent_result(session, claim_id, agent)
    read = claim.incident_description if source == "form" else claim.attachments
    return {"input": read, "output": [e.model_dump(mode="json") for e in records],
            "model": run.model if run else None, "errors": run.errors if run else [],
            "metadata": {"model": run.model, "status": run.status, "seconds": run.seconds,  # model: also for non-LLMs
                         "records": len(records)} if run else None}


def safely(session: Session, claim_id: str, step: Callable[[], T]) -> T | None:
    """Run one claim's step in a background run or a loop over claims. The agents already turn their own failures
    into records (guarded); this catches the rest (the decision, the database). The error is logged and stored as a
    failed "decision" run, so the Operations page shows why the claim has no new decision, and the next claim still
    runs. Returns None when the step failed.
    """
    try:
        return step()
    except Exception as exc:  # noqa: BLE001 - one claim never stops a background run or the other claims
        reason = f"{type(exc).__name__}: {exc}"
        log.exception("claim %s: no decision (%s)", claim_id, reason)
        try:
            session.rollback()
            session.add(AgentRunRow(claim_id=claim_id, agent=DECISION_STEP, status="error", model=None,
                                    evidence_count=0, errors=[reason]))
            session.commit()
        except Exception:  # noqa: BLE001 - the database itself may be what failed
            log.exception("claim %s: the failure could not be stored either", claim_id)
        return None


def run_claim(session: Session, claim_id: str, models: Models, settings: Settings) -> DecisionRecord:
    """Every step for one stored claim. The agents run only when step 1 passed: an invalid claim goes straight to
    rule 1.
    """
    claim = session.get(ClaimRow, claim_id)
    if claim is None:
        raise KeyError(claim_id)
    if claim.status == "received":
        if models.detector is not None:
            detector, locator = models.detector, models.locator
            guarded(session, claim_id, IMAGE_AGENT, "image", lambda: run_image_agent(
                session, session.get(ClaimRow, claim_id), detector, AgentConfig.from_settings(settings), locator))
        if models.documents is not None:
            client = models.documents
            guarded(session, claim_id, documents.DOCUMENT_AGENT, "pdf",
                    lambda: documents.extract_claim(session, claim_id, client, settings))
        if models.audio is not None:
            transcriber, reader = models.audio, models.statement
            guarded(session, claim_id, AUDIO_AGENT, "audio",
                    lambda: run_audio_agent(session, claim_id, transcriber, settings, reader))
        if models.sides is not None:
            reader = models.sides
            guarded(session, claim_id, SIDE_AGENT, "form", lambda: run_side_reader(session, claim_id, reader))
    return decide_claim(session, claim_id, models.search)


def transcribe_only(claim_id: str, settings: Settings) -> None:
    """Only the audio agent, on a claim that has a voice statement; the speech model is freed after it."""
    with one_run_at_a_time, new_session() as session:
        claim = session.get(ClaimRow, claim_id)
        if claim is None or voice_path(claim) is None:
            return
        transcriber, reader = speech_model(), statement_reader(settings)
        try:
            guarded(session, claim_id, AUDIO_AGENT, "audio",
                    lambda: run_audio_agent(session, claim_id, transcriber, settings, reader))
        finally:
            transcriber.unload()


def run_after_submit(claim_id: str) -> None:
    """After a claim is sent from the portal: the agents that are switched on (VERICLAIM_ANALYSE_ON_SUBMIT for the
    images, VERICLAIM_EXTRACT_ON_SUBMIT for the documents, VERICLAIM_TRANSCRIBE_VOICE for the voice statement), then
    the decision. With neither the images nor the documents read, the voice statement is still transcribed (alone,
    with no decision), so the workspace always shows what the customer said.
    """
    settings = get_settings()
    if not (settings.analyse_on_submit or settings.extract_on_submit):
        if settings.transcribe_voice:
            transcribe_only(claim_id, settings)
        return
    with one_run_at_a_time, new_session() as session:
        models = default_models(settings, images=settings.analyse_on_submit,
                                read_documents=settings.extract_on_submit)
        try:
            safely(session, claim_id, partial(run_claim, session, claim_id, models, settings))
        finally:
            if models.audio is not None:
                models.audio.unload()
