"""Section-aware contract index with BM25 retrieval.

Contracts are chunked by clause heading (``## Clause C-01 - Title``), never by fixed-size windows, so a citation
always maps to exactly one clause. Each clause keeps a SHA-256 of its text so the citation validator can check
that the text quoted in the EvidenceStore is the text of the contract file.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from rank_bm25 import BM25Okapi

from vericlaim.textnorm import words

DEFAULT_CONTRACT = (Path(__file__).resolve().parents[2] / "data" / "synthetic-dataset" / "contracts"
                    / "auto-policy-synthetic.md")
HEADING = re.compile(r"^##\s+Clause\s+(C-\d{2})\s*[-–—:]\s*(.+?)\s*$", re.M)
STOPWORDS = set("a an the of to and or is are be by for in on when with from this that it its as not any".split())


def tokens(text: str) -> list[str]:
    out = []
    for w in words(text.replace("_", " ")):
        if w in STOPWORDS:
            continue
        out.append(w[:-1] if len(w) > 4 and w.endswith("s") else w)
    return out


def text_hash(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Clause:
    clause_id: str
    title: str
    text: str
    sha256: str


@dataclass(frozen=True)
class Hit:
    clause: Clause
    score: float
    rank: int


class ContractIndex:
    def __init__(self, path: str | Path = DEFAULT_CONTRACT):
        self.path = Path(path)
        raw = self.path.read_text(encoding="utf-8")
        matches = list(HEADING.finditer(raw))
        self.clauses: dict[str, Clause] = {}
        for i, m in enumerate(matches):
            end = matches[i + 1].start() if i + 1 < len(matches) else len(raw)
            body = raw[m.end():end].strip()
            self.clauses[m.group(1)] = Clause(m.group(1), m.group(2), body, text_hash(body))
        if not self.clauses:
            raise ValueError(f"no '## Clause C-XX - Title' sections found in {self.path}")
        self._ids = list(self.clauses)
        self._bm25 = BM25Okapi([tokens(c.title + " " + c.text) for c in self.clauses.values()])

    @property
    def name(self) -> str:
        return self.path.name

    def retrieve(self, query: str, k: int = 3) -> list[Hit]:
        scores = self._bm25.get_scores(tokens(query))
        order = sorted(range(len(scores)), key=lambda i: (-scores[i], self._ids[i]))
        return [Hit(self.clauses[self._ids[i]], float(scores[i]), r + 1) for r, i in enumerate(order[:k])
                if scores[i] > 0]
