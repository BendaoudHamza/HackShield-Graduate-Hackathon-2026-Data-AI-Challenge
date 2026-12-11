"""Calibrate and measure the policy RAG readers on the dev set (spec 005, T017, T018, T024). Never on holdout.

    VERICLAIM_DATABASE_URL=postgresql+psycopg://vericlaim:vericlaim@localhost:5432/vericlaim_eval \\
        uv run python -m vericlaim.rag_eval ../data/mock-dataset/dev [--readers keywords,hybrid,rerank,hybrid+rerank]

Reads the stores that `vericlaim eval` left in the database (the agents' records, without the old ev-contract-*
ones), asks each claim's questions again with each set of readers, and reports:

- every reader's scores of the right and the wrong clauses, per question, and a threshold sweep;
- per set of readers: recall of the right clauses, wrong clauses kept, questions with no clause, time per claim;
- the decisions again from those records (the arbiter is pure), compared with expected-results.json.

Right clauses of the synthetic contract, per question and incident type (written from the clause texts):
dates: C-01 for a collision; cover: C-01 for a collision (C-02, its exclusion, is kept by rule: neither right nor
wrong), C-02 for a mechanical failure; evidence C-03; contradictions C-04; amount C-05; theft and glass: no clause
for dates and cover (the contract has none).
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import statistics
import time
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.engine import make_url

from vericlaim import policy_rag
from vericlaim.arbiter import decide
from vericlaim.config import get_settings
from vericlaim.db import ClaimRow, DecisionRow, new_session
from vericlaim.evaluate import differences
from vericlaim.models import EvidenceStore
from vericlaim.orchestrator import contract_clauses

NEUTRAL = {("cover_exclusion", "collision"): {"C-02"}}


def right_clauses(aspect: str, kind: str) -> set[str]:
    if aspect in ("dates", "cover_exclusion"):
        if kind == "collision":
            return {"C-01"}
        return {"C-02"} if (aspect, kind) == ("cover_exclusion", "mechanical_failure") else set()
    return {"evidence": {"C-03"}, "contradictions": {"C-04"}, "amount": {"C-05"}}[aspect]


def stored_claims(folder: Path) -> list[tuple[str, EvidenceStore, int | None, set[str], list]]:
    """The latest stored store of each claim of the set, without its ev-contract-* records, with its contract."""
    ids = [c["claim_id"] for c in json.loads((folder / "cases.json").read_text(encoding="utf-8"))]
    claims = []
    with new_session() as session:
        for claim_id in ids:
            row = session.scalar(select(DecisionRow).where(DecisionRow.claim_id == claim_id)
                                 .order_by(DecisionRow.decision_id.desc()).limit(1))
            if row is None:
                continue
            store = EvidenceStore.model_validate(row.store)
            store.evidences = [e for e in store.evidences if not e.evidence_id.startswith("ev-contract-")]
            claim = session.get(ClaimRow, claim_id)
            version, clause_ids = contract_clauses(session, claim)
            _, _, clauses = policy_rag.policy_clauses(session, claim)
            claims.append((claim_id, store, version, clause_ids, clauses))
    return claims


def readers_for(name: str, search: policy_rag.Search) -> policy_rag.Readers:
    return policy_rag.Readers(embedder=search.embedder if "hybrid" in name else None,
                              reranker=search.reranker if "rerank" in name else None)


def kind_of(store: EvidenceStore) -> str | None:
    return next((e.attributes.get("type") for e in store.evidences if e.evidence_id == "ev-form-incident-type"), None)


def score_table(claims, search: policy_rag.Search, cfg: policy_rag.RagConfig) -> dict[str, dict]:
    """Every reader's score of every candidate clause of every question, split into right and wrong."""
    table: dict[str, dict] = defaultdict(lambda: {"right": defaultdict(list), "wrong": defaultdict(list)})
    readers = policy_rag.Readers(search.embedder, search.reranker)
    big = dataclasses.replace(cfg, rerank_candidates=1000)
    for claim_id, store, _, _, clauses in claims:
        kind = kind_of(store)
        index, pool = policy_rag._Index(clauses), policy_rag.candidates(clauses, kind, cfg)
        subject = set(policy_rag.terms(" ".join([kind, *cfg.incident_types[kind][1]])))
        for query in policy_rag.build_queries(store, cfg):
            scores = policy_rag.score_clauses(query, pool, index, subject, big, readers)
            right, neutral = right_clauses(query.aspect, kind), NEUTRAL.get((query.aspect, kind), set())
            for clause_id, by_reader in scores.items():
                if clause_id in neutral:
                    continue
                side = "right" if clause_id in right else "wrong"
                for reader, value in by_reader.items():
                    table[query.aspect][side][reader].append((value, claim_id, clause_id))
    return table


def print_scores(table: dict[str, dict]) -> None:
    print("\nScores of the right and wrong clauses, per question (lowest right / highest wrong):")
    for aspect, sides in table.items():
        for reader in ("keywords", "dense", "rerank"):
            right, wrong = sides["right"].get(reader, []), sides["wrong"].get(reader, [])
            if right or wrong:
                low = min(right) if right else None
                high = max(wrong) if wrong else None
                print(f"  {aspect:15} {reader:8} right min {low[0] if low else '-':>7} ({low[1] if low else ''})"
                      f"   wrong max {high[0] if high else '-':>7} ({high[1] + ' ' + high[2] if high else ''})")


def sweep(table: dict[str, dict], reader: str) -> None:
    right = [v for sides in table.values() for v, *_ in sides["right"].get(reader, [])]
    wrong = [v for sides in table.values() for v, *_ in sides["wrong"].get(reader, [])]
    if not right:
        return
    print(f"\nThreshold sweep, {reader} alone (right found / {len(right)}, wrong kept / {len(wrong)}):")
    for t in (0.05, 0.1, 0.2, 0.3, 0.35, 0.4, 0.45, 0.5, 0.6, 0.7, 0.8, 0.9):
        print(f"  {t:4}: right {sum(v >= t for v in right):4}   wrong {sum(v >= t for v in wrong):4}")


def measure(name: str, claims, expected: dict, search: policy_rag.Search, cfg: policy_rag.RagConfig) -> dict:
    """One set of readers on every claim: recall, wrong kept, no-clause questions, decisions, time."""
    found = right_total = wrong = none = 0
    wrong_kept, decisions_off, seconds = [], [], []
    for claim_id, store, version, clause_ids, clauses in claims:
        readers = readers_for(name, search)
        started = time.perf_counter()
        records = policy_rag.search_claim(store, clauses, "contract", version, cfg=cfg, readers=readers)
        seconds.append(time.perf_counter() - started)
        kind = kind_of(store)
        for q in {e.attributes["aspect"] for e in records}:
            hits = {e.attributes["clause_id"] for e in records
                    if e.attributes.get("aspect") == q and e.attributes.get("clause_id")
                    and e.attributes.get("reader") != "rule"}
            right = right_clauses(q, kind)
            found += len(hits & right)
            right_total += len(right)
            bad = hits - right - NEUTRAL.get((q, kind), set())
            wrong += len(bad)
            wrong_kept += [(claim_id, q, k) for k in sorted(bad)]
            none += not hits
        full = EvidenceStore(claim_id=store.claim_id, evidences=store.evidences + records, fraud=store.fraud,
                             consistency=store.consistency)
        problems = differences(decide(full, clause_ids, version), expected[claim_id])
        if problems:
            decisions_off.append((claim_id, problems))
        if readers.errors:
            decisions_off.append((claim_id, readers.errors))
    return {"readers": name, "recall": f"{found}/{right_total}", "wrong_kept": wrong, "no_clause": none,
            "decisions_off": decisions_off, "wrong_examples": wrong_kept[:6],
            "ms_per_claim": round(1000 * statistics.mean(seconds), 1),
            "ms_max": round(1000 * max(seconds), 1)}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--readers", default="keywords,hybrid,rerank,hybrid+rerank")
    parser.add_argument("--scores", action="store_true", help="print every reader's scores and a threshold sweep")
    args = parser.parse_args(argv)
    if "holdout" in args.dataset.name:
        print("refused: thresholds are calibrated on dev only, never on holdout (T018)")
        return 2
    settings = get_settings()
    print(f"database {make_url(settings.database_url).database}, set {args.dataset}")
    cfg = policy_rag.config()
    expected = {e["claim_id"]: e for e in json.loads((args.dataset / "expected-results.json").read_text())}
    claims = stored_claims(args.dataset)
    print(f"{len(claims)} stored claims of {len(expected)}")
    needed = args.readers + (",hybrid+rerank" if args.scores else "")
    search = policy_rag.Search(
        embedder=policy_rag.OllamaEmbedder(settings, cfg.dense_model) if "hybrid" in needed else None,
        reranker=policy_rag.TransformersReranker(cfg.rerank_model, settings.rerank_device)
        if "rerank" in needed else None)
    if args.scores:
        table = score_table(claims, search, cfg)
        print_scores(table)
        for reader in ("dense", "rerank"):
            sweep(table, reader)
    print()
    for name in args.readers.split(","):
        result = measure(name, claims, expected, search, cfg)
        print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
