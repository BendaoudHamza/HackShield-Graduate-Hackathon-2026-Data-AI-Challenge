"""Long-contract demo of the policy RAG (spec 005, T019): index a real insurer's general conditions (a PDF kept on
this computer, never committed), ask hand-written questions, and measure recall@3 for each reader. A demo of how
the search holds on a long document, not a graded metric.

    uv run python -m vericlaim.long_contract data/raw/long-contract/axa-mon-auto-cg.pdf \\
        ../specs/005-policy-rag/long-contract-queries.yaml [--readers keywords,dense,hybrid,rerank]

The PDF is cut into its numbered sections (6.1, 6.2, ...) and each section into windows of about 180 words. A
question is answered at rank k when one of the k best windows belongs to a section listed as relevant for it.
"""

from __future__ import annotations

import argparse
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml
from pypdf import PdfReader

from vericlaim import policy_rag
from vericlaim.config import get_settings
from vericlaim.models import Clause, PolicyQuery
from vericlaim.rag_readers import OllamaEmbedder, TransformersReranker, cosine, rrf

_HEADING = re.compile(r"^(\d{1,2})\.(?:(\d{1,2})\.)?\s+(\S.{2,})$")
_PAGE_REF = re.compile(r"\bp\.\s?\d+\s*$")


@dataclass
class Section:
    number: str  # "6" or "6.1"
    title: str
    lines: list[str]


def pdf_pages(path: Path) -> list[str]:
    return [page.extract_text() or "" for page in PdfReader(path).pages]


def sections(pages: Sequence[str]) -> list[Section]:
    """The numbered sections of the document, in order. Table-of-contents pages (a third of their lines or more end
    with a 'p.12' reference) are skipped, and a heading counts only in reading order: chapter n+1 after chapter n,
    n.m inside chapter n, so numbered lists inside a section stay text.
    """
    found: list[Section] = [Section("0", "front matter", [])]
    chapter, section = 0, 0
    for page in pages:
        lines = page.splitlines()
        if 3 * sum(bool(_PAGE_REF.search(line)) for line in lines) >= max(len(lines), 1):
            continue
        for line in lines:
            match = _HEADING.match(line.strip())
            if match:
                n, m = int(match[1]), int(match[2]) if match[2] else 0
                if (m == 0 and n == chapter + 1) or (n == chapter and m == section + 1) or \
                        (m == 1 and n == chapter + 1):
                    chapter, section = n, m
                    found.append(Section(f"{n}.{m}" if m else str(n), match[3].strip(), []))
                    continue
            found[-1].lines.append(line)
    return found


def windows(found: Sequence[Section], size: int = 180, overlap: int = 40) -> list[Clause]:
    """Each section cut into windows of `size` words that overlap by `overlap`, as clauses `<section>#<n>`."""
    clauses = []
    for s in found:
        words = " ".join(s.lines).split()
        if len(words) < 15:
            continue
        step = size - overlap
        for n, start in enumerate(range(0, max(len(words) - overlap, 1), step), start=1):
            clauses.append(Clause(clause_id=f"{s.number}#{n}", title=f"{s.number} {s.title}",
                                  text=" ".join(words[start:start + size]), kind="general"))
    return clauses


def section_of(clause_id: str) -> str:
    return clause_id.split("#", 1)[0]


def relevant(clause_id: str, sections_: Sequence[str]) -> bool:
    number = section_of(clause_id)
    return any(number == s or number.startswith(s + ".") for s in sections_)


def rank(question: str, clauses: Sequence[Clause], reader: str, embedder=None, reranker=None,
         candidates: int = 20) -> list[tuple[str, float]]:
    """The clause ids, best first, with the reader's score."""
    index = policy_rag._Index(clauses)
    words = list(dict.fromkeys(policy_rag.terms(question)))
    keyword = {c.clause_id: index.score(words, set(), c.clause_id) for c in clauses}
    order = lambda scores: sorted(scores, key=lambda i: -scores[i])  # noqa: E731
    if reader == "keywords":
        return [(i, keyword[i]) for i in order(keyword)]
    vectors = embedder.embed([question, *(f"{c.title}. {c.text}" for c in clauses)])
    dense = {c.clause_id: cosine(vectors[0], v) for c, v in zip(clauses, vectors[1:], strict=True)}
    if reader == "dense":
        return [(i, round(dense[i], 4)) for i in order(dense)]
    fused = rrf([order(keyword), order(dense)])
    if reader == "hybrid":
        return [(i, round(fused[i], 5)) for i in order(fused)]
    best = order(fused)[:candidates]
    text = {c.clause_id: f"{c.title}. {c.text}" for c in clauses}
    scores = dict(zip(best, reranker.score(question, [text[i] for i in best]), strict=True))
    return [(i, scores[i]) for i in order(scores)]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("pdf", type=Path)
    parser.add_argument("queries", type=Path)
    parser.add_argument("--readers", default="keywords,dense,hybrid,rerank")
    args = parser.parse_args(argv)
    spec = yaml.safe_load(args.queries.read_text(encoding="utf-8"))
    clauses = windows(sections(pdf_pages(args.pdf)))
    print(f"{args.pdf.name}: {len(clauses)} windows from {len({section_of(c.clause_id) for c in clauses})} sections")
    cfg, settings = policy_rag.config(), get_settings()
    embedder = OllamaEmbedder(settings, cfg.dense_model)
    reranker = TransformersReranker(cfg.rerank_model, settings.rerank_device)
    for reader in args.readers.split(","):
        for language in ("fr", "en"):
            hits, started = 0, time.perf_counter()
            for q in spec["queries"]:
                PolicyQuery(aspect="cover_exclusion", text=q[language], filled_from=["hand-written"])  # validated
                top = rank(q[language], clauses, reader, embedder, reranker)[:3]
                ok = any(relevant(i, q["relevant"]) for i, _ in top)
                hits += ok
                shown = ", ".join(f"{i} {s:.3g}" for i, s in top)
                print(f"  {reader:8} {language} {q['id']} {'hit ' if ok else 'MISS'} [{shown}]  {q[language]}")
            seconds = (time.perf_counter() - started) / len(spec["queries"])
            print(f"{reader:8} {language} recall@3 {hits}/{len(spec['queries'])}  {seconds:.2f} s per question")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
