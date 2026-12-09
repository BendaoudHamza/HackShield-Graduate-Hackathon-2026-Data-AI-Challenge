"""Orchestrateur deterministe de VeriClaim.

Le coordinateur est du code : il fixe l'ordre des etapes, les reessais et les
etats d'erreur. Aucune etape n'est choisie dynamiquement.

Etapes :
1. validation du dossier ;
2. agents specialistes (formulaire, documents, images) -> EvidenceStore ;
3. auditeur de coherence, puis score de fraude ;
4. recherche des clauses du contrat ;
5. controle du schema, decision de l'arbitre, controle des citations.

Etats d'erreur observables : invalid_input, low_quality, extraction_failed,
citation_invalid, needs_human_review (et error pour une panne inattendue).
"""

import json
import time
from pathlib import Path
from typing import Callable, Optional

import jsonschema

from vericlaim import arbiter, consistency, contract_rag, fraud
from vericlaim.agents import document_agent, form_agent, image_agent
from vericlaim.agents.document_agent import ExtractionFailed
from vericlaim.agents.image_agent import LowQuality
from vericlaim.models import AgentStatus, Consistency, Decision, Evidence, EvidenceStore
from vericlaim.validation import validate_claim

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "contracts" / "evidence-store.schema.json"
DEFAULT_CONTRACT = ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
MAX_ATTEMPTS = 2

# Issue de validation deja couverte par MISSING_FILE dans l'audit de coherence
MISSING_FILE_ISSUE = "piece jointe introuvable"

_schema_cache: Optional[dict] = None


def _add_error(store: EvidenceStore, message: str) -> None:
    """Ajoute une erreur au store sans doublon."""
    if message not in store.errors:
        store.errors.append(message)


def _run_agent(name: str, fn: Callable[[], list[Evidence]], store: EvidenceStore) -> list[Evidence]:
    """Execute un agent avec reessai et trace son statut dans le store.

    - LowQuality      -> low_quality, sans reessai (la piece est inexploitable) ;
    - ExtractionFailed -> extraction_failed, sans reessai (le contenu ne changera pas) ;
    - autre exception -> reessai jusqu'a MAX_ATTEMPTS, puis error.
    """
    debut = time.perf_counter()
    statut, message, tentatives = "ok", "", 0
    preuves: list[Evidence] = []

    while tentatives < MAX_ATTEMPTS:
        tentatives += 1
        try:
            preuves = fn()
            statut, message = "ok", ""
            break
        except LowQuality as erreur:
            statut, message = "low_quality", str(erreur)
            break
        except ExtractionFailed as erreur:
            statut, message = "extraction_failed", str(erreur)
            break
        except Exception as erreur:
            statut, message = "error", f"{type(erreur).__name__}: {erreur}"

    # Une preuve deja presente (meme identifiant) n'est pas ajoutee une seconde fois
    ajoutees = []
    for preuve in preuves:
        if store.get(preuve.evidence_id) is None:
            store.evidences.append(preuve)
            ajoutees.append(preuve)
        else:
            _add_error(store, f"extraction_failed: {name} - preuve en double ignoree ({preuve.evidence_id})")

    latence = round((time.perf_counter() - debut) * 1000, 2)
    store.agents.append(AgentStatus(
        agent=name, status=statut, message=message, attempts=tentatives, latency_ms=latence,
    ))
    if statut != "ok":
        _add_error(store, f"{statut}: {name} - {message}")
    return ajoutees


def build_evidence_store(claim: dict, base_dir: Path, policies: Optional[list] = None,
                         contract_path: Path = DEFAULT_CONTRACT) -> EvidenceStore:
    """Construit l'EvidenceStore d'un dossier en suivant les etapes dans un ordre fixe."""
    normalise = validate_claim(claim, Path(base_dir), policies)
    claim_id = normalise.claim_id or "inconnu"

    # Dossier invalide : on s'arrete, l'erreur reste visible dans le store
    if not normalise.is_valid:
        return EvidenceStore(
            claim_id=claim_id,
            errors=list(normalise.fatal),
            consistency=Consistency(status="ambiguous", issues=list(normalise.fatal)),
        )

    store = EvidenceStore(claim_id=claim_id)

    # Agents specialistes
    _run_agent("form_agent", lambda: form_agent.run(normalise), store)

    index_document = 0
    for piece in normalise.attachments:
        if not piece.exists or not piece.supported:
            continue
        if piece.kind == "document":
            index_document += 1
            _run_agent(
                f"document_agent:{piece.path.name}",
                lambda p=piece.path, i=index_document: document_agent.run(p, i),
                store,
            )
        else:
            _run_agent(f"image_agent:{piece.path.name}", lambda p=piece.path: image_agent.run(p), store)

    # Coherence : audit des preuves + issues non bloquantes de la validation
    store.consistency = consistency.audit(store)
    for issue in normalise.issues:
        if not issue.startswith(MISSING_FILE_ISSUE):
            store.consistency.issues.append(issue)

    # Fraude
    store.fraud = fraud.score(store)

    # Clauses du contrat
    _run_agent("contract_rag", lambda: contract_rag.retrieve(store, Path(contract_path)), store)

    return store


def _load_schema() -> dict:
    global _schema_cache
    if _schema_cache is None:
        _schema_cache = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return _schema_cache


def validate_store_schema(store: EvidenceStore) -> None:
    """Verifie le store contre le schema officiel ; leve jsonschema.ValidationError sinon."""
    jsonschema.validate(store.model_dump(mode="json"), _load_schema())


def process_claim(claim: dict, base_dir: Path, policies: Optional[list] = None,
                  contract_path: Path = DEFAULT_CONTRACT) -> tuple[Decision, EvidenceStore]:
    """Traite un dossier de bout en bout et retourne (decision, EvidenceStore)."""
    debut = time.perf_counter()
    store = build_evidence_store(claim, base_dir, policies, contract_path)

    # Controle du contrat d'interface avant de passer la main a l'arbitre
    try:
        validate_store_schema(store)
    except jsonschema.ValidationError as erreur:
        _add_error(store, f"invalid_input: EvidenceStore non conforme au schema ({erreur.message})")

    # L'arbitre ne recoit que l'EvidenceStore
    decision = arbiter.decide(store)

    # Toute citation doit exister dans l'EvidenceStore
    invalides = arbiter.validate_citations(decision, store)
    if invalides:
        decision.decision = "undetermined"
        decision.route = "human_review"
        decision.confidence = 0.0
        decision.eligible_amount_eur = None
        decision.errors.append(f"citation_invalid: {invalides}")

    # Fusion des erreurs du store et de la decision, sans doublon
    erreurs = []
    for erreur in store.errors + decision.errors:
        if erreur not in erreurs:
            erreurs.append(erreur)

    decision.needs_human_review = decision.route != "automatic"
    if decision.needs_human_review and "needs_human_review" not in erreurs:
        erreurs.append("needs_human_review")
    decision.errors = erreurs

    decision.letter_draft = arbiter.letter(decision)
    decision.latency_ms = round((time.perf_counter() - debut) * 1000, 2)
    return decision, store
