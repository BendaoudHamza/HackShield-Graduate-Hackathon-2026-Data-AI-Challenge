"""Build and query an in-memory BM25 index of local policy information."""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypedDict

import bm25s


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_POLICIES_PATH = (
    REPOSITORY_ROOT / "data" / "synthetic-dataset" / "policies.json"
)
DEFAULT_CONTRACT_PATH = (
    REPOSITORY_ROOT
    / "data"
    / "synthetic-dataset"
    / "contracts"
    / "auto-policy-synthetic.md"
)
CLAUSE_HEADING = re.compile(r"(?m)^##\s+Clause\s+(C-\d+)\s+-\s+(.+?)\s*$")


@dataclass(frozen=True)
class PolicyDocument:
    """A naturally bounded policy record or contract clause."""

    content: str
    source_type: Literal["policy_record", "contract_clause"]
    source_id: str
    source_path: str


class PolicyMetadata(TypedDict):
    source_type: Literal["policy_record", "contract_clause"]
    source_id: str
    source_path: str


class RetrievedPolicy(TypedDict):
    content: str
    metadata: PolicyMetadata
    score: float


def build_policy_documents(
    policy_records: list[dict],
    contract_text: str,
    policy_source: str = "data/synthetic-dataset/policies.json",
    contract_source: str = (
        "data/synthetic-dataset/contracts/auto-policy-synthetic.md"
    ),
) -> list[PolicyDocument]:
    """Create one searchable document per policy record and contract clause."""
    documents = []

    for record in policy_records:
        policy_id = record.get("policy_id")
        if not isinstance(policy_id, str) or not policy_id:
            raise ValueError("Each policy record must have a policy_id.")

        documents.append(
            PolicyDocument(
                content=json.dumps(record, ensure_ascii=False, sort_keys=True),
                source_type="policy_record",
                source_id=policy_id,
                source_path=policy_source,
            )
        )

    headings = list(CLAUSE_HEADING.finditer(contract_text))
    if not headings:
        raise ValueError("No numbered policy clauses were found in the contract.")

    for index, heading in enumerate(headings):
        end = (
            headings[index + 1].start()
            if index + 1 < len(headings)
            else len(contract_text)
        )
        documents.append(
            PolicyDocument(
                content=contract_text[heading.start() : end].strip(),
                source_type="contract_clause",
                source_id=heading.group(1),
                source_path=contract_source,
            )
        )

    if not documents:
        raise ValueError("No policy records or clauses were provided.")

    return documents


def load_policy_documents(
    policies_path: Path = DEFAULT_POLICIES_PATH,
    contract_path: Path = DEFAULT_CONTRACT_PATH,
) -> list[PolicyDocument]:
    """Load local policy JSON and Markdown, then normalize their contents."""
    policies_path = policies_path.resolve()
    contract_path = contract_path.resolve()

    with policies_path.open(encoding="utf-8") as policies_file:
        policy_records = json.load(policies_file)
    if not isinstance(policy_records, list) or not all(
        isinstance(record, dict) for record in policy_records
    ):
        raise ValueError("Policy JSON must contain a list of policy objects.")

    contract_text = contract_path.read_text(encoding="utf-8")
    return build_policy_documents(
        policy_records=policy_records,
        contract_text=contract_text,
        policy_source=_display_path(policies_path),
        contract_source=_display_path(contract_path),
    )


def _display_path(path: Path) -> str:
    """Keep repository files as relative references in search results."""
    try:
        return path.relative_to(REPOSITORY_ROOT).as_posix()
    except ValueError:
        return str(path)


def _query_text(query: str | Mapping[str, object]) -> str:
    if isinstance(query, str):
        text = query.strip()
    elif isinstance(query, Mapping):
        text = json.dumps(query, ensure_ascii=False, sort_keys=True)
    else:
        raise TypeError("Query must be a string or a mapping.")

    if not text:
        raise ValueError("Query must not be empty.")
    return text


class PolicyIndex:
    """In-memory BM25 index with source-aware retrieval results."""

    def __init__(self, documents: list[PolicyDocument]) -> None:
        if not documents:
            raise ValueError("Cannot create a policy index with no documents.")

        self.documents = documents
        tokenized_documents = bm25s.tokenize(
            [document.content for document in documents],
            stopwords=[],
            show_progress=False,
        )
        self._retriever = bm25s.BM25()
        self._retriever.index(tokenized_documents, show_progress=False)

    def retrieve(
        self, query: str | Mapping[str, object], top_k: int = 3
    ) -> list[RetrievedPolicy]:
        """Return the highest-scoring policy records and clauses for a query."""
        if top_k < 1:
            raise ValueError("top_k must be at least 1.")

        query_tokens = bm25s.tokenize(
            _query_text(query),
            stopwords=[],
            show_progress=False,
        )
        if not query_tokens.ids[0]:
            raise ValueError("Query must contain searchable terms.")

        indexes, scores = self._retriever.retrieve(
            query_tokens,
            k=min(top_k, len(self.documents)),
            show_progress=False,
        )

        results: list[RetrievedPolicy] = []
        for document_index, score in zip(indexes[0], scores[0]):
            score = float(score)
            if score <= 0:
                continue

            document = self.documents[int(document_index)]
            results.append(
                {
                    "content": document.content,
                    "metadata": {
                        "source_type": document.source_type,
                        "source_id": document.source_id,
                        "source_path": document.source_path,
                    },
                    "score": score,
                }
            )

        return results


def load_policy_index(
    policies_path: Path = DEFAULT_POLICIES_PATH,
    contract_path: Path = DEFAULT_CONTRACT_PATH,
) -> PolicyIndex:
    """Load both local policy sources and build an in-memory search index."""
    return PolicyIndex(load_policy_documents(policies_path, contract_path))
