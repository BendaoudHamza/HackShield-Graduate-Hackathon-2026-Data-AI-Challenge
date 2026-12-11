"""Make the final claim decision from a validated EvidenceStore."""

import json
from pathlib import Path

from pydantic import ValidationError

from src.indexing import PolicyIndex, load_policy_index
from src.llm.text_provider import OpenRouterTextAnalyzer, TextAnalyzer
from src.prompts import get_judger_sys_prompt
from src.schemas import ClaimDecision, EvidenceStore

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
HIGH_FRAUD_SCORE = 0.7


class ClaimJudger:
    """Retrieve supporting clauses and decide using an EvidenceStore only."""

    def __init__(
        self,
        text_analyzer: TextAnalyzer | None = None,
        policy_index: PolicyIndex | None = None,
    ) -> None:
        self.text_analyzer = text_analyzer or OpenRouterTextAnalyzer(
            sys_prompt=get_judger_sys_prompt()
        )
        self.policy_index = policy_index or load_policy_index()

    def _retrieve_contract_clauses(
        self, evidence_store: EvidenceStore
    ) -> list[dict[str, str]]:
        """Search clauses using every contract evidence item as query text."""
        # Collect only 'contract' evidences to be used as query of retrieving
        contract_evidence = [
            evidence.model_dump(mode="json")
            for evidence in evidence_store.evidences
            if evidence.source_type == "contract"
        ]
        if not contract_evidence:
            print("No contrat evidence to use against clauses")
            return []

        clauses: dict[str, dict[str, str]] = {}
        for evidence in contract_evidence:
            query = json.dumps(evidence, ensure_ascii=False, sort_keys=True)
            results = self.policy_index.retrieve(
                query, top_k=len(self.policy_index.documents)
            )
            for result in results:
                metadata = result["metadata"]
                if metadata["source_type"] != "contract_clause":
                    continue
                clause_id = metadata["source_id"]
                clauses[clause_id] = {
                    "clause_id": clause_id,
                    "source_path": metadata["source_path"],
                    "content": result["content"],
                }

        return list(clauses.values())

    @staticmethod
    def _has_amount_overstatement(evidence_store: EvidenceStore) -> bool:
        """Check whether the declared repair amount exceeds the estimate."""
        declared_amounts = [
            evidence.attributes.get("amount_eur")
            for evidence in evidence_store.evidences
            if evidence.source_type == "form"
        ]
        estimates = [
            evidence.attributes.get("amount_eur")
            for evidence in evidence_store.evidences
            if evidence.source_type == "pdf"
        ]
        for declared in declared_amounts:
            for estimate in estimates:
                if (
                    isinstance(declared, (int, float))
                    and isinstance(estimate, (int, float))
                    and declared > estimate
                ):
                    return True
        return False

    def judge(self, evidence_store: EvidenceStore) -> ClaimDecision:
        """Decide from the store and clauses retrieved from its contract data."""
        retrieved_clauses = self._retrieve_contract_clauses(evidence_store)
        response = self.text_analyzer.complete(
            json.dumps(
                {
                    "evidence_store": evidence_store.model_dump(mode="json"),
                    "retrieved_contract_clauses": retrieved_clauses,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        try:
            payload = json.loads(response)
        except json.JSONDecodeError as error:
            raise ValueError("Judger response must be valid JSON.") from error

        try:
            decision = ClaimDecision.model_validate(payload)
        except ValidationError as error:
            details = "; ".join(
                f"{'.'.join(str(part) for part in issue['loc'])}: "
                f"{issue['msg']}"
                for issue in error.errors()
            )
            raise ValueError( f"Judger response does not match expected schema: {details}") from error

        if decision.claim_id != evidence_store.claim_id:
            raise ValueError( "Judger response claim_id does not match the EvidenceStore.")

        available_citations = { clause["clause_id"] for clause in retrieved_clauses }

        if (
            decision.coverage_decision == "covered"
            and self._has_amount_overstatement(evidence_store)
        ):
            high_risk = evidence_store.fraud.score >= HIGH_FRAUD_SCORE
            fraud_clauses = [
                clause["clause_id"]
                for clause in retrieved_clauses
                if high_risk and "fraud review" in clause["content"].lower()
            ]
            decision = ClaimDecision.model_validate(
                decision.model_dump()
                | {
                    "coverage_decision": "undetermined",
                    "route": "fraud_review" if high_risk else "human_review",
                    "fraud_risk": "high" if high_risk else decision.fraud_risk,
                    "required_citations": list(
                        dict.fromkeys(
                            [*decision.required_citations, *fraud_clauses]
                        )
                    ),
                    "confidence": min(decision.confidence, 0.65),
                    "needs_human_review": True,
                    "explanation": (
                        "The declared repair amount exceeds the documented "
                        "estimate. This discrepancy requires review; it is "
                        "not proof of fraud, so coverage remains undetermined."
                    ),
                }
            )
        
        invalid_citations = set(decision.required_citations) - available_citations
        if invalid_citations:
            raise ValueError(
                "Judger cited clauses that were not retrieved: "
                + ", ".join(sorted(invalid_citations))
            )

        return decision

    def judge_file(
        self,
        evidence_store_path: Path,
        claim_id: str,
        decision_path: Path | None = None,
    ) -> Path:
        """Judge the matching store and upsert its decision in a JSON array."""
        stored_data = json.loads(
            evidence_store_path.read_text(encoding="utf-8")
        )
        if isinstance(stored_data, dict):
            stored_data = [stored_data]
        if not isinstance(stored_data, list):
            raise ValueError("EvidenceStore file must contain an object or array.")

        evidence_stores = [
            EvidenceStore.model_validate(item) for item in stored_data
        ]
        matching_stores = [
            item for item in evidence_stores if item.claim_id == claim_id
        ]
        if len(matching_stores) != 1:
            raise ValueError(
                f"Expected one EvidenceStore for {claim_id!r}; found "
                f"{len(matching_stores)}."
            )
        evidence_store = matching_stores[0]
        decision = self.judge(evidence_store)
        if decision_path is None:
            decision_path = REPOSITORY_ROOT / "data" / "output" / "decision.json"

        decision_path.parent.mkdir(parents=True, exist_ok=True)
        decisions: list[ClaimDecision | dict] = []
        if decision_path.exists():
            existing = json.loads(decision_path.read_text(encoding="utf-8"))
            if isinstance(existing, dict):
                existing = [existing]
            if not isinstance(existing, list):
                raise ValueError("Decision file must contain an object or array.")
            for item in existing:
                if not isinstance(item, dict):
                    raise ValueError("Each decision entry must be an object.")
                if item.get("claim_id") == decision.claim_id:
                    continue

                new_fields = {"confidence", "needs_human_review", "explanation"}
                if new_fields.issubset(item):
                    decisions.append(ClaimDecision.model_validate(item))
                    continue

                legacy_fields = {
                    "claim_id",
                    "coverage_decision",
                    "route",
                    "fraud_risk",
                    "required_citations",
                }
                if legacy_fields.issubset(item):
                    decisions.append(item)
                    continue
                raise ValueError("Existing decision entry has an invalid schema.")
        decisions.append(decision)
        decision_path.write_text(
            json.dumps(
                [
                    item
                    if isinstance(item, dict)
                    else item.model_dump(mode="json")
                    for item in decisions
                ],
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        return decision_path
