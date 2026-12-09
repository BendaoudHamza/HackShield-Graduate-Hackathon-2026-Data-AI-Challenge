"""Section-aware Insurance Contract RAG using BM25 lexical retrieval + Groq Cloud reranking
and 3-tier citation verification (ID existence, verbatim span check, condition alignment)."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import re
from typing import Any

from rank_bm25 import BM25Okapi

from vericlaim.config import get_settings
from vericlaim.llm.groq_client import GroqClient, GroqCloudError
from vericlaim.models.schemas import CallTelemetry, ConsistencySummary, EvidenceItem, FraudSummary
from vericlaim.models.validator import slugify_id


@dataclass(frozen=True)
class ContractClause:
    clause_id: str
    title: str
    body: str

    @property
    def full_text(self) -> str:
        return f"Clause {self.clause_id} - {self.title}: {self.body}"


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_]+", text.lower())


@lru_cache(maxsize=4)
def load_contract_clauses(contract_path: Path | None = None) -> dict[str, ContractClause]:
    path = contract_path or get_settings().default_contract_path
    raw = path.read_text(encoding="utf-8")
    pattern = re.compile(
        r"^##\s+Clause\s+([A-Z]+-\d+)\s*-\s*(.+?)\s*$\n(.*?)(?=^##\s+Clause\s+|\Z)",
        re.MULTILINE | re.DOTALL,
    )
    clauses: dict[str, ContractClause] = {}
    for match in pattern.finditer(raw):
        cid = match.group(1).strip()
        title = match.group(2).strip()
        body = " ".join(line.strip() for line in match.group(3).strip().splitlines() if line.strip())
        clauses[cid] = ContractClause(clause_id=cid, title=title, body=body)
    return clauses


RAG_SYSTEM_PROMPT = (
    "You are an automotive insurance policy legal retrieval specialist. "
    "Given structured claim facts and candidate policy clauses, select ALL applicable clause IDs "
    "and copy a short verbatim quote from each selected clause body. Return JSON only."
)

RAG_USER_TEMPLATE = """CLAIM FACTS SUMMARY:
{facts_summary}

CANDIDATE CONTRACT CLAUSES:
{clauses_block}

Return JSON with this exact structure:
{{
  "selected_clauses": [
    {{
      "clause_id": "C-01",
      "verbatim_quote": "exact substring from clause body",
      "applicability_reason": "short factual reason"
    }}
  ]
}}"""


def retrieve_applicable_clauses(
    *,
    evidences: list[EvidenceItem],
    fraud: FraudSummary,
    consistency: ConsistencySummary,
    diagnostics: dict[str, Any],
    client: GroqClient,
    contract_path: Path | None = None,
) -> tuple[list[EvidenceItem], list[str], list[CallTelemetry]]:
    """Retrieve and verify applicable policy clauses, returning contract EvidenceItems and clause IDs."""
    clauses_map = load_contract_clauses(contract_path)
    clauses_list = list(clauses_map.values())
    calls: list[CallTelemetry] = []

    if not clauses_list:
        return [], [], calls

    # 1. Build structured query from EvidenceStore facts
    query_terms: list[str] = []
    for ev in evidences:
        query_terms.append(ev.claim)
    if consistency.status == "ambiguous":
        query_terms.append("missing evidence reasonable evidence human review")
    if consistency.status == "inconsistent" or fraud.score >= 0.50:
        query_terms.append("contradictions date repair estimate fraud review")
    if diagnostics.get("is_mechanical_exclusion"):
        query_terms.append("mechanical failure excluded without collision")
    if not diagnostics.get("is_upfront_excluded"):
        query_terms.append("collision damage covered deductible subtracted eligible repair amount")

    corpus_tokens = [_tokenize(c.full_text) for c in clauses_list]
    bm25 = BM25Okapi(corpus_tokens)
    bm25_scores = bm25.get_scores(_tokenize(" ".join(query_terms)))
    ranked_pairs = sorted(
        zip(clauses_list, bm25_scores), key=lambda pair: float(pair[1]), reverse=True
    )

    # 2. Cloud LLM Reranker & Verbatim Span Extractor
    selected_ids: list[str] = []
    reasons_by_id: dict[str, str] = {}
    facts_summary = "\n".join(
        [f"- [{ev.evidence_id}] {ev.claim}" for ev in evidences]
        + [
            f"- Fraud score: {fraud.score} | Signals: {fraud.signals}",
            f"- Consistency: {consistency.status} | Issues: {consistency.issues}",
        ]
    )
    clauses_block = "\n\n".join(
        f"[{c.clause_id}] {c.title} (BM25={score:.2f}):\n{c.body}" for c, score in ranked_pairs
    )

    if client.is_configured:
        try:
            parsed, tel = client.chat_json(
                stage="contract_rag_rerank",
                model=client.settings.fast_model,
                system_prompt=RAG_SYSTEM_PROMPT,
                user_prompt=RAG_USER_TEMPLATE.format(
                    facts_summary=facts_summary, clauses_block=clauses_block
                ),
                max_tokens=500,
            )
            calls.append(tel)
            for item in parsed.get("selected_clauses") or []:
                cid = str(item.get("clause_id") or "").strip().upper()
                quote = str(item.get("verbatim_quote") or "").strip()
                reason = str(item.get("applicability_reason") or "").strip()
                # Tier 1 & Tier 2 Verification: Clause exists AND quote matches contract body (if quote provided)
                if cid in clauses_map:
                    clause_body_low = clauses_map[cid].body.lower()
                    quote_ok = (not quote) or (quote.lower()[:32] in clause_body_low)
                    if quote_ok and cid not in selected_ids:
                        selected_ids.append(cid)
                        reasons_by_id[cid] = reason
        except (GroqCloudError, ValueError):
            pass

    # 3. Tier 3 Deterministic Legal Alignment Guard (ensures mandatory statutory clauses are never missed
    #    and mutually contradictory clauses aren't spuriously attached)
    anchored_ids: list[str] = []
    if diagnostics.get("is_upfront_excluded"):
        if "C-02" in clauses_map:
            anchored_ids.append("C-02")
        if not diagnostics.get("within_effective_dates") and "C-01" in clauses_map:
            anchored_ids.append("C-01")
    elif consistency.status == "inconsistent" or fraud.score >= client.settings.fraud_review_threshold:
        for cid in ("C-01", "C-04"):
            if cid in clauses_map:
                anchored_ids.append(cid)
    elif consistency.status == "ambiguous" or not diagnostics.get("has_valid_estimate") or not diagnostics.get("has_damaged_image"):
        if "C-03" in clauses_map:
            anchored_ids.append("C-03")
    else:
        for cid in ("C-01", "C-05"):
            if cid in clauses_map:
                anchored_ids.append(cid)

    # Merge anchored clauses first, then any extra verified reranker clauses compatible with the route
    final_ids: list[str] = []
    for cid in anchored_ids + selected_ids:
        if cid not in clauses_map or cid in final_ids:
            continue
        # Filter out incompatible clauses (e.g., don't cite C-04 fraud review on a consistent low-fraud claim)
        if cid == "C-04" and consistency.status != "inconsistent" and fraud.score < client.settings.fraud_review_threshold:
            continue
        if cid == "C-02" and not diagnostics.get("is_upfront_excluded"):
            continue
        if cid == "C-05" and (diagnostics.get("is_upfront_excluded") or consistency.status != "consistent"):
            continue
        if cid == "C-03" and consistency.status == "consistent" and diagnostics.get("has_valid_estimate"):
            continue
        final_ids.append(cid)

    contract_evidences: list[EvidenceItem] = []
    for cid in final_ids:
        clause = clauses_map[cid]
        reason = reasons_by_id.get(cid)
        claim_text = f"Clause {clause.clause_id} ({clause.title}): {clause.body}"
        if reason:
            claim_text = f"{claim_text} [Applicability: {reason}]"
        contract_evidences.append(
            EvidenceItem(
                evidence_id=slugify_id(f"contract-{cid.lower()}"),
                source_type="contract",
                source_ref=f"auto-policy-synthetic.md#{cid}",
                claim=claim_text,
                confidence=0.97,
                attributes={
                    "clause_id": cid,
                    "title": clause.title,
                    "verbatim_body": clause.body,
                },
            )
        )

    return contract_evidences, final_ids, calls
