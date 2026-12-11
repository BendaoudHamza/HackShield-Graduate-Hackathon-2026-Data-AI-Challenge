"""Aggregate claim evidence and retrieved policy into risk assessments."""

import json
from pathlib import Path
from typing import Protocol

from pydantic import ValidationError

from src.indexing import PolicyIndex, RetrievedPolicy, load_policy_index
from src.llm.text_provider import OpenRouterTextAnalyzer
from src.prompts import get_aggregator_sys_prompt
from src.schemas import (
    AggregatorAssessment,
    Claim,
    Evidence,
    EvidenceStore,
)

POLICY_RETRIEVAL_TOP_K = 10
REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


class TextCompleter(Protocol):
    """Minimal interface needed from the configured text-model provider."""

    def complete(self, user_message: str) -> str: ...


def parse_aggregator_response(response: str) -> AggregatorAssessment:
    """Parse the model's strict fraud-and-consistency JSON object."""
    try:
        payload = json.loads(response)
    except json.JSONDecodeError as error:
        # Accept a JSON object wrapped in a Markdown fence or short prose.
        try:
            start = response.index("{")
            end = response.rindex("}") + 1
            payload = json.loads(response[start:end])
        except (ValueError, json.JSONDecodeError) as fallback_error:
            raise ValueError(
                "Aggregator response must contain a valid JSON object."
            ) from fallback_error

    if not isinstance(payload, dict):
        raise ValueError("Aggregator response must be a JSON object.")

    try:
        return AggregatorAssessment.model_validate(payload)
    except ValidationError as error:
        details = "; ".join(
            f"{'.'.join(str(part) for part in issue['loc'])}: "
            f"{issue['msg']}"
            for issue in error.errors()
        )
        raise ValueError(
            "Aggregator response does not match expected schema: "
            f"{details}"
        ) from error


class EvidenceAggregator:
    """Use a text model to assess fraud and consistency across claim sources."""

    def __init__(
        self,
        claim: Claim | None = None,
        evidences: list[Evidence] | None = None,
        text_analyzer: TextCompleter | None = None,
        policy_index: PolicyIndex | None = None,
    ) -> None:
        self.claim = claim
        self.evidences = evidences or []
        self.text_analyzer = text_analyzer or OpenRouterTextAnalyzer(
            sys_prompt=get_aggregator_sys_prompt()
        )
        self.policy_index = policy_index or load_policy_index()

    def _retrieve_internal_policy(self) -> list[RetrievedPolicy]:
        """Find local policy records and clauses related to the claim policy."""
        if self.claim is None:
            raise ValueError("A claim is required before aggregation.")
        return self.policy_index.retrieve(
            query=self.claim.policy.model_dump(),
            top_k=POLICY_RETRIEVAL_TOP_K,
        )

    # Inject (claim, evidences, internal policy, user provided policy) and return model response
    def aggregate(
        self,
        claim: Claim | None = None,
        evidences: list[Evidence] | None = None,
    ) -> AggregatorAssessment:
        """Assess the claim and evidence against retrieved policy candidates."""
        if claim is not None:
            self.claim = claim
        if evidences is not None:
            self.evidences = evidences
        if self.claim is None:
            raise ValueError("A claim is required before aggregation.")

        retrieved_policy = self._retrieve_internal_policy()
        user_message = json.dumps(
            {
                "claim": self.claim.model_dump(mode="json"),
                "evidence": [
                    evidence.model_dump(mode="json")
                    for evidence in self.evidences
                ],
                "retrieved_policy_candidates": retrieved_policy,
            },
            ensure_ascii=False,
            indent=2,
        )
        return parse_aggregator_response(
            self.text_analyzer.complete(user_message)
        )

    def build_evidence_store_file(
        self,
        assessment: AggregatorAssessment,
        output_path: Path | None = None,
    ) -> Path:
        """
        Based on arguments and model fraud/consistency calculations
        Validate and write this claim's EvidenceStore JSON file.

        """
        if not output_path:
            output_path: Path = Path(
                REPOSITORY_ROOT / "data" / "output" / "evidence-store.json",
            )
        if self.claim is None:
            raise ValueError("A claim is required to build an EvidenceStore.")
        store = EvidenceStore(
            claim_id=self.claim.claim_id,
            domain=self.claim.domain,
            evidences=self.evidences,
            fraud=assessment.fraud,
            consistency=assessment.consistency,
        )

        output_path.parent.mkdir(parents=True, exist_ok=True)
        stores: list[EvidenceStore] = []
        if output_path.exists():
            existing = json.loads(output_path.read_text(encoding="utf-8"))
            if isinstance(existing, dict):
                existing = [existing]
            if not isinstance(existing, list):
                raise ValueError("EvidenceStore file must contain an object or array.")
            for item in existing:
                existing_store = EvidenceStore.model_validate(item)
                if existing_store.claim_id != store.claim_id:
                    stores.append(existing_store)
        stores.append(store)
        output_path.write_text(
            json.dumps(
                [item.model_dump(mode="json") for item in stores],
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        return output_path
