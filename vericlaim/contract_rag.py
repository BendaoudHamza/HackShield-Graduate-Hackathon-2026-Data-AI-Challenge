"""Recherche des clauses du contrat pertinentes pour un dossier (RAG contractuel).

Les clauses sont indexees avec BM25, sans bibliotheque externe.
Les requetes sont construites a partir de l'EvidenceStore uniquement ;
chaque clause retenue devient une preuve "contract" citable par l'arbitre.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from vericlaim.models import Evidence, EvidenceStore

# Titre d'une clause : "## Clause C-01 - Collision damage"
CLAUSE_RE = re.compile(r"^##\s+Clause\s+(C-\d+)\s+-\s+(.+?)\s*$", re.MULTILINE)

# Petits mots anglais sans valeur pour la recherche
STOP_WORDS = {
    "the", "and", "for", "are", "was", "were", "with", "without", "that", "this",
    "from", "between", "when", "not", "does", "its", "has", "have", "any",
    "per", "into", "than", "then", "but", "all", "may",
}

# Seuil de fraude au-dela duquel on cherche la clause de revue fraude
FRAUD_QUERY_THRESHOLD = 0.3

# Requetes types
QUERY_MECHANICAL = "mechanical failure without collision excluded"
QUERY_COLLISION = "collision damage covered effective dates consistent declared event"
QUERY_DEDUCTIBLE = "deductible subtracted covered claim accepted repair amount"
QUERY_MISSING = "missing evidence description damage human review"
QUERY_FRAUD = "fraud review material contradictions declared date repair estimate"


@dataclass
class Clause:
    """Une clause du contrat."""

    clause_id: str
    title: str
    text: str


def load_clauses(path: Path) -> list[Clause]:
    """Decoupe le contrat markdown en clauses."""
    contenu = Path(path).read_text(encoding="utf-8")
    titres = list(CLAUSE_RE.finditer(contenu))
    clauses = []
    for i, match in enumerate(titres):
        # Le texte va jusqu'au titre suivant (ou jusqu'a la fin du fichier)
        fin = titres[i + 1].start() if i + 1 < len(titres) else len(contenu)
        texte = " ".join(contenu[match.end():fin].split())
        clauses.append(Clause(clause_id=match.group(1), title=match.group(2), text=texte))
    return clauses


def tokenize(texte: str) -> list[str]:
    """Minuscules, mots de plus de 2 lettres, petits mots ignores, "s" final retire."""
    mots = []
    for mot in re.findall(r"[a-z0-9]+", texte.lower()):
        if len(mot) <= 2 or mot in STOP_WORDS:
            continue
        if mot.endswith("s") and len(mot) > 3:
            mot = mot[:-1]
        mots.append(mot)
    return mots


class BM25:
    """Index BM25 classique sur une liste de clauses."""

    def __init__(self, clauses: list[Clause], k1: float = 1.5, b: float = 0.75):
        self.clauses = clauses
        self.k1 = k1
        self.b = b
        # Le titre est compte deux fois pour lui donner plus de poids
        self.docs = [tokenize(f"{c.title} {c.title} {c.text}") for c in clauses]
        self.freqs = [Counter(doc) for doc in self.docs]
        self.avg_len = sum(len(d) for d in self.docs) / len(self.docs) if self.docs else 0.0

        # Nombre de documents contenant chaque mot
        doc_freq = Counter()
        for doc in self.docs:
            doc_freq.update(set(doc))
        n = len(self.docs)
        self.idf = {
            mot: math.log(1 + (n - df + 0.5) / (df + 0.5))
            for mot, df in doc_freq.items()
        }

    def _score(self, index: int, termes: list[str]) -> float:
        freq = self.freqs[index]
        longueur = len(self.docs[index])
        total = 0.0
        for terme in termes:
            tf = freq.get(terme, 0)
            if tf == 0:
                continue
            norme = self.k1 * (1 - self.b + self.b * longueur / self.avg_len)
            total += self.idf[terme] * tf * (self.k1 + 1) / (tf + norme)
        return total

    def search(self, query: str, k: int = 3) -> list[tuple[Clause, float]]:
        """Retourne les k meilleures clauses avec un score strictement positif."""
        termes = tokenize(query)
        resultats = []
        for i, clause in enumerate(self.clauses):
            score = self._score(i, termes)
            if score > 0:
                resultats.append((clause, score))
        resultats.sort(key=lambda r: r[1], reverse=True)
        return resultats[:k]


def build_queries(store: EvidenceStore) -> list[str]:
    """Construit les requetes (en anglais, comme le contrat) a partir des preuves."""
    requetes = []

    preuve_type = store.get("ev-form-incident-type")
    type_incident = str(preuve_type.attributes.get("incident_type", "")).lower() if preuve_type else ""
    if "mechanical" in type_incident:
        requetes.append(QUERY_MECHANICAL)
    elif type_incident == "collision":
        requetes.append(QUERY_COLLISION)
        requetes.append(QUERY_DEDUCTIBLE)

    devis_absent = store.get("ev-pdf-estimate-amount") is None
    images_absentes = not store.by_source("image")
    description_absente = store.get("ev-form-description") is None
    if devis_absent or images_absentes or description_absente:
        requetes.append(QUERY_MISSING)

    if store.consistency.status != "consistent" or store.fraud.score >= FRAUD_QUERY_THRESHOLD:
        requetes.append(QUERY_FRAUD)

    return requetes


def retrieve(store: EvidenceStore, contract_path: Path) -> list[Evidence]:
    """Retourne une preuve "contract" par clause retenue (meilleure clause par requete)."""
    index = BM25(load_clauses(contract_path))

    # Pour chaque clause, on garde la requete qui lui donne le meilleur score
    retenues: dict[str, tuple[Clause, float, str]] = {}
    for requete in build_queries(store):
        resultats = index.search(requete, k=1)
        if not resultats:
            continue
        clause, score = resultats[0]
        if clause.clause_id not in retenues or score > retenues[clause.clause_id][1]:
            retenues[clause.clause_id] = (clause, score, requete)

    preuves = []
    for clause, score, requete in sorted(retenues.values(), key=lambda r: r[0].clause_id):
        preuves.append(Evidence(
            evidence_id=f"ev-contract-{clause.clause_id.lower()}",
            source_type="contract",
            source_ref=f"{Path(contract_path).name}#{clause.clause_id}",
            claim=f"Clause {clause.clause_id} ({clause.title}) : {clause.text}",
            confidence=min(1.0, 0.5 + score / 10),
            attributes={
                "clause_id": clause.clause_id,
                "title": clause.title,
                "bm25": round(score, 3),
                "query": requete,
            },
        ))
    return preuves
