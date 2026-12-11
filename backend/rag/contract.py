from __future__ import annotations

import re
from pathlib import Path

from rank_bm25 import BM25Okapi

from backend.evidence.models import ContractClause


HEADING = re.compile(r"^## Clause (C-\d{2}) - (.+)$", re.MULTILINE)
TOKEN = re.compile(r"[a-z0-9_]+")


def parse_contract(path: Path) -> list[ContractClause]:
    text = path.read_text(encoding="utf-8")
    matches = list(HEADING.finditer(text))
    clauses: list[ContractClause] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[match.end() : end].strip()
        clauses.append(ContractClause(clause_id=match.group(1), title=match.group(2), text=body, source_ref=f"{path.name}#{match.group(1)}"))
    return clauses


def search_clauses(query: str, clauses: list[ContractClause], limit: int = 3) -> list[ContractClause]:
    if not query.strip() or not clauses or limit <= 0:
        return []
    corpus = [TOKEN.findall(f"{c.title} {c.text}".lower()) for c in clauses]
    scores = BM25Okapi(corpus).get_scores(TOKEN.findall(query.lower()))
    ranked = sorted(zip(clauses, scores, strict=True), key=lambda item: item[1], reverse=True)
    return [clause.model_copy(update={"score": float(score)}) for clause, score in ranked[:limit]]
