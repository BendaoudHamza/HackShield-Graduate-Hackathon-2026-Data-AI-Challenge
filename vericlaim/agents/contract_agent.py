"""Tache 4 - Raisonneur de contrat : RAG avec citations verifiees (F4).

1. Decoupage du contrat par clause ("## Clause C-0x - Titre") : une clause = un passage,
   son identifiant est conserve tel quel (c'est lui qui sera cite).
2. Questions : a partir des preuves de l'EvidenceStore (type de sinistre, pieces,
   contradictions...), on pose au contrat des questions fixes et documentees.
3. Recherche hybride : BM25 (mots-cles, rank_bm25) + similarite dense
   (sentence-transformers, optionnelle : si le modele n'est pas disponible,
   BM25 seul, et c'est trace dans les attributs).
4. Chaque clause retenue devient une preuve `ev-contract-c-0x` avec son texte
   exact, sa question et son score. L'arbitre ne cite que ces preuves-la.

Le jeu de questions est petit et explicite : c'est voulu (tracabilite).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from vericlaim.config import CONTRACT_PATH
from vericlaim.schemas import Evidence

CLAUSE_RE = re.compile(r"^##\s*Clause\s+(C-\d+)\s*-\s*(.+?)\s*$", re.M)
DENSE_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
DENSE_WEIGHT = 0.5
STOPWORDS = {"the", "a", "an", "of", "is", "are", "and", "or", "to", "when", "in", "on", "by", "it", "be",
             "from", "this", "that", "with", "for", "not", "does", "what", "which", "if", "its", "itself"}


@dataclass(frozen=True)
class Clause:
    clause_id: str
    title: str
    text: str


def load_clauses(path: Path = CONTRACT_PATH) -> list[Clause]:
    md = Path(path).read_text(encoding="utf-8")
    heads = list(CLAUSE_RE.finditer(md))
    clauses = []
    for i, h in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(md)
        body = re.sub(r"\s+", " ", md[h.end():end]).strip()
        clauses.append(Clause(h.group(1), h.group(2), body))
    return clauses


def stem(token: str) -> str:
    """Racinisation minimale (anglais) : covered/coverage/covers -> cover."""
    for suffix in ("age", "ing", "ed", "es", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            return token[: -len(suffix)]
    return token


def tokenize(text: str) -> list[str]:
    toks = re.findall(r"[a-z0-9]+", text.lower().replace("_", " "))
    return [stem(t) for t in toks if t not in STOPWORDS]


class HybridRetriever:
    def __init__(self, clauses: list[Clause], use_dense: bool = True):
        from rank_bm25 import BM25Okapi
        self.clauses = clauses
        docs = [f"{c.title} {c.text}" for c in clauses]
        self.bm25 = BM25Okapi([tokenize(d) for d in docs])
        self.dense = None
        if use_dense:
            try:
                from sentence_transformers import SentenceTransformer
                self.dense = SentenceTransformer(DENSE_MODEL)
                self.doc_emb = self.dense.encode(docs, normalize_embeddings=True)
            except Exception:
                self.dense = None   # modele indisponible (hors ligne...) : BM25 seul
        self.mode = "bm25+dense" if self.dense is not None else "bm25"

    def search(self, query: str) -> list[tuple[Clause, float]]:
        bm = self.bm25.get_scores(tokenize(query))
        top = max(bm) or 1.0
        scores = [b / top for b in bm]
        if self.dense is not None:
            q = self.dense.encode([query], normalize_embeddings=True)[0]
            cos = (self.doc_emb @ q).tolist()
            scores = [(1 - DENSE_WEIGHT) * s + DENSE_WEIGHT * max(c, 0.0) for s, c in zip(scores, cos)]
        return sorted(zip(self.clauses, scores), key=lambda x: -x[1])


@lru_cache(maxsize=2)
def get_retriever(path: str = str(CONTRACT_PATH), use_dense: bool = True) -> HybridRetriever:
    return HybridRetriever(load_clauses(Path(path)), use_dense)


def build_questions(evidences: list[Evidence]) -> dict[str, str]:
    """Questions posees au contrat, construites a partir des preuves (jamais des pieces brutes)."""
    by_id = {e.evidence_id: e for e in evidences}
    itype = by_id.get("ev-form-incident-type")
    incident_type = (itype.attributes.get("incident_type") if itype else "damage") or "damage"
    words = incident_type.replace("_", " ")
    return {
        "coverage": f"Is {words} damage covered by the policy?",
        "missing_evidence": "What happens when evidence of the damage is missing? human review",
        "fraud_review": "Material contradictions between declared date, damage description and repair estimate: "
                        "fraud review",
        "deductible": "Deductible subtracted from the eligible repair amount when a covered claim is accepted",
    }


def retrieve_clauses(evidences: list[Evidence], use_dense: bool = True) -> tuple[list[Evidence], dict]:
    """Renvoie (preuves contractuelles, trace de recherche {question: [(clause, score)...]})."""
    retriever = get_retriever(use_dense=use_dense)
    trace, chosen = {}, {}
    for key, question in build_questions(evidences).items():
        ranked = retriever.search(question)
        trace[key] = {"question": question, "mode": retriever.mode,
                      "ranking": [(c.clause_id, round(s, 3)) for c, s in ranked[:3]]}
        best, score = ranked[0]
        chosen.setdefault(best.clause_id, {"clause": best, "questions": [], "score": 0.0})
        chosen[best.clause_id]["questions"].append(key)
        chosen[best.clause_id]["score"] = max(chosen[best.clause_id]["score"], score)

    evidences_out = []
    for cid, item in sorted(chosen.items()):
        c: Clause = item["clause"]
        evidences_out.append(Evidence(
            evidence_id=f"ev-contract-{cid.lower()}", source_type="contract",
            source_ref=f"auto-policy-synthetic.md#{cid}",
            claim=f"Clause {cid} ({c.title}) : {c.text}",
            confidence=round(min(1.0, 0.5 + 0.5 * item["score"]), 3),
            attributes={"clause_id": cid, "title": c.title, "answers": item["questions"],
                        "retrieval_score": round(item["score"], 3), "retrieval_mode": retriever.mode},
        ))
    return evidences_out, trace


def clause_ids(path: Path = CONTRACT_PATH) -> set[str]:
    return {c.clause_id for c in load_clauses(path)}
