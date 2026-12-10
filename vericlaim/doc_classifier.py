"""Local document classifier service.

Stage 1 - pretrained model `AyoubChLin/XLM-RoBERTa-CompanyDocs-v2`, loaded from a
          local directory with `local_files_only=True` (no network, no API).
Stage 2 - automotive-context validator (deterministic lexicon), because a generic
          "quote" is not enough: VeriClaim only accepts *automotive repair* quotes.

The model labels are read from `model.config.id2label` at load time; nothing is
hard-coded except the name of the class we look for ("quote").

The service never extracts or decides vehicle model, damaged area, claimed amount or
quotation date - those fields stay human-controlled.
"""
from __future__ import annotations

import re
import threading
import time
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from .config import DOC_MODEL_DIR, DOC_QUOTE_MIN_PROB
from .text_extract import ExtractionError, extract_text

QUOTE_LABEL = "quote"
ACCEPTED, REJECTED, MANUAL_REVIEW = "accepted", "rejected", "manual_review"


class ClassifierUnavailable(RuntimeError):
    """Model files or dependencies missing. The message says how to fix it."""


# --------------------------------------------------------------------------- model
class LocalDocModel:
    """Thin wrapper around a local Transformers sequence classifier."""

    def __init__(self, model_dir: str | Path = DOC_MODEL_DIR):
        self.model_dir = Path(model_dir)
        self._lock = threading.Lock()
        self._tok = None
        self._model = None
        self.id2label: dict[int, str] = {}
        self.load_seconds: float | None = None

    def load(self) -> None:
        if self._model is not None:
            return
        with self._lock:
            if self._model is not None:
                return
            try:
                import torch  # noqa: F401
                from transformers import AutoModelForSequenceClassification, AutoTokenizer
            except ImportError as exc:
                raise ClassifierUnavailable(
                    f"Dependance manquante ({exc.name}). Installez : pip install torch transformers"
                ) from exc
            if not (self.model_dir / "config.json").exists():
                raise ClassifierUnavailable(
                    f"Modele introuvable dans {self.model_dir}. Lancez une fois (en ligne) : "
                    "python scripts/download_models.py"
                )
            t0 = time.perf_counter()
            try:
                self._tok = AutoTokenizer.from_pretrained(self.model_dir, local_files_only=True)
                self._model = AutoModelForSequenceClassification.from_pretrained(
                    self.model_dir, local_files_only=True
                ).eval()
            except Exception as exc:  # corrupt / partial download
                self._tok = self._model = None
                raise ClassifierUnavailable(f"Echec du chargement du modele : {exc}") from exc
            self.id2label = {int(k): v for k, v in self._model.config.id2label.items()}
            self.load_seconds = time.perf_counter() - t0

    def predict(self, text: str) -> list[tuple[str, float]]:
        """Return all labels sorted by probability."""
        self.load()
        import torch

        enc = self._tok(text, truncation=True, max_length=512, return_tensors="pt")
        with torch.no_grad():
            probs = torch.softmax(self._model(**enc).logits, dim=-1)[0].tolist()
        return sorted(((self.id2label[i], p) for i, p in enumerate(probs)), key=lambda x: -x[1])


# ------------------------------------------------------------- automotive validator
def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = text.lower().replace("’", "'")
    return re.sub(r"\s+", " ", text)


# term -> weight. Matched on accent-stripped lowercase text, word-boundary aware.
AUTO_TERMS: dict[str, int] = {
    "devis de reparation": 3, "repair estimate": 3, "repair quote": 3, "ordre de reparation": 2,
    "carrosserie": 2, "pare-chocs": 2, "pare chocs": 2, "parechoc": 2, "bumper": 2,
    "aile avant": 2, "aile arriere": 2, "fender": 2, "portiere": 2, "car door": 2,
    "capot": 2, "hood": 1, "bonnet": 1, "hayon": 2, "coffre": 1, "pare-brise": 2, "windshield": 2,
    "retroviseur": 2, "phare": 2, "optique": 1, "feu arriere": 2, "headlight": 2, "jante": 1,
    "bas de caisse": 2, "debosselage": 2, "redressage": 2, "dent repair": 2,
    "immatriculation": 2, "plaque": 1, "kilometrage": 2, "mileage": 2, "chassis": 1, "vin": 1,
    "garage": 2, "atelier": 1, "body shop": 2, "main d'oeuvre": 2, "main-d'oeuvre": 2, "labour": 1,
    "peinture": 1, "paint": 1, "vehicule": 2, "vehicle": 2, "automobile": 2, "voiture": 2,
    "sinistre": 1, "expert": 1, "pieces": 1, "parts": 1,
}
QUOTE_CUES = ("devis", "estimate", "quotation", "quote", "estimation", "montant total", "total ttc")

NEGATIVE_TERMS: dict[str, dict[str, int]] = {
    "restaurant_receipt": {"restaurant": 3, "serveur": 2, "table ": 1, "menu": 1, "tajine": 2,
                           "boisson": 1, "pourboire": 2, "merci de votre visite": 2, "couverts": 2,
                           "waiter": 2, "tip": 1, "cafe": 1, "pizza": 2, "dessert": 2},
    "bank_statement": {"releve de compte": 3, "bank statement": 3, "solde": 2, "iban": 2,
                       "virement": 2, "prelevement": 2, "balance": 1, "bic": 1, "debit": 1, "credit": 1},
    "cv": {"curriculum": 3, "experience professionnelle": 3, "competences": 2, "formation": 1,
           "linkedin": 2, "work experience": 3, "skills": 2, "centres d'interet": 2, "langues": 1},
    "academic": {"universite": 2, "university": 2, "releve de notes": 3, "semestre": 2,
                 "etudiant": 2, "abstract": 2, "these": 1, "thesis": 2, "bibliographie": 2,
                 "references": 1, "module": 1, "master": 1, "licence": 1},
    "shopping_invoice": {"supermarche": 3, "carte fidelite": 3, "panier": 2, "caisse": 2,
                         "qte": 1, "articles": 1, "magasin": 2, "ticket de caisse": 3, "promo": 1,
                         "livraison gratuite": 2, "commande en ligne": 2},
}


def _match(text: str, terms: dict[str, int]) -> dict[str, int]:
    hits = {}
    for term, w in terms.items():
        if re.search(r"(?<![a-z])" + re.escape(term.strip()) + r"(?![a-z])", text):
            hits[term.strip()] = w
    return hits


@dataclass
class ContextCheck:
    auto_score: int
    auto_terms: list[str]
    has_quote_cue: bool
    negative_category: str | None
    negative_score: int
    negative_terms: list[str]


def automotive_context(text: str) -> ContextCheck:
    t = _norm(text)
    auto = _match(t, AUTO_TERMS)
    cue = any(c in t for c in QUOTE_CUES)
    best_cat, best_hits = None, {}
    for cat, terms in NEGATIVE_TERMS.items():
        hits = _match(t, terms)
        if sum(hits.values()) > sum(best_hits.values()):
            best_cat, best_hits = cat, hits
    return ContextCheck(
        auto_score=sum(auto.values()), auto_terms=sorted(auto), has_quote_cue=cue,
        negative_category=best_cat, negative_score=sum(best_hits.values()),
        negative_terms=sorted(best_hits),
    )


# ---------------------------------------------------------------------- verdict
AUTO_STRONG = 5
AUTO_WEAK = 2
AUTO_VERY_STRONG = 12
NEG_STRONG = 3


@dataclass
class DocVerdict:
    status: str  # accepted | rejected | manual_review
    reasons: list[str]
    model_label: str | None
    model_confidence: float | None
    model_top3: list[tuple[str, float]]
    quote_probability: float | None
    context: dict
    extraction_method: str | None
    text_chars: int
    latency_ms: float
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["model_top3"] = [[lbl, round(p, 4)] for lbl, p in self.model_top3]
        return d


def decide(preds: list[tuple[str, float]] | None, ctx: ContextCheck, text_chars: int) -> tuple[str, list[str]]:
    """Pure decision rule combining model output and automotive context."""
    if text_chars < 20:
        return MANUAL_REVIEW, ["Texte extrait trop court ou vide : document illisible, verification humaine requise."]
    if preds is None:
        # No model: the deterministic automotive validator still decides the clear cases.
        if ctx.negative_score >= NEG_STRONG and ctx.negative_score > ctx.auto_score:
            return REJECTED, ["Classifieur indisponible.", f"Document non pertinent detecte : {ctx.negative_category}."]
        if ctx.auto_score < AUTO_WEAK:
            return REJECTED, ["Classifieur indisponible.",
                              f"Aucun contexte automobile (score {ctx.auto_score}) : ce n'est pas un devis de reparation."]
        return MANUAL_REVIEW, ["Classifieur indisponible : contexte automobile present, verification humaine requise."]
    label, conf = preds[0]
    p_quote = dict(preds).get(QUOTE_LABEL, 0.0)
    model_quote = label == QUOTE_LABEL and p_quote >= DOC_QUOTE_MIN_PROB
    auto_strong = ctx.auto_score >= AUTO_STRONG and ctx.has_quote_cue
    reasons = [f"Modele : {label} ({conf:.2f}), P(quote)={p_quote:.2f}.",
               f"Contexte automobile : score {ctx.auto_score} ({', '.join(ctx.auto_terms[:8]) or 'aucun terme'})."]

    if ctx.negative_score >= NEG_STRONG and ctx.negative_score > ctx.auto_score:
        return REJECTED, reasons + [f"Document non pertinent detecte : {ctx.negative_category} "
                                    f"({', '.join(ctx.negative_terms[:6])})."]
    if model_quote and auto_strong:
        return ACCEPTED, reasons + ["Devis de reparation automobile reconnu (modele + contexte)."]
    if auto_strong and ctx.auto_score >= AUTO_VERY_STRONG and ctx.negative_score < 2:
        # The generic company-docs model does not know garage quotes (measured: 3/10 misses);
        # a very strong automotive-repair vocabulary with no contrary sign is enough.
        return ACCEPTED, reasons + [f"Devis de reparation automobile reconnu sur le contexte (score {ctx.auto_score}), "
                                    f"bien que le modele generaliste predise '{label}'."]
    if auto_strong:
        return MANUAL_REVIEW, reasons + ["Contexte automobile fort mais le modele ne predit pas 'quote' : "
                                         "verification humaine."]
    if model_quote and ctx.auto_score < AUTO_WEAK:
        return REJECTED, reasons + ["Devis commercial sans contexte automobile : non recevable comme devis de reparation."]
    if not model_quote and ctx.auto_score < AUTO_WEAK:
        return REJECTED, reasons + [f"Ni devis ni contexte automobile (classe predite : {label})."]
    return MANUAL_REVIEW, reasons + ["Signaux insuffisants ou contradictoires : verification humaine."]


class DocumentClassifierService:
    """Reusable service used by the upload endpoint and the pipeline's document agent."""

    def __init__(self, model: LocalDocModel | None = None,
                 predictor: Callable[[str], list[tuple[str, float]]] | None = None):
        self.model = model or LocalDocModel()
        self._predictor = predictor  # injectable for unit tests

    def status(self) -> dict:
        try:
            self.model.load()
            return {"available": True, "model_dir": str(self.model.model_dir),
                    "labels": self.model.id2label, "load_seconds": self.model.load_seconds}
        except ClassifierUnavailable as exc:
            return {"available": False, "error": str(exc), "model_dir": str(self.model.model_dir)}

    def classify_text(self, text: str, extraction_method: str | None = None,
                      warnings: list[str] | None = None) -> DocVerdict:
        t0 = time.perf_counter()
        warnings = list(warnings or [])
        preds = None
        if len(text.strip()) >= 20:
            try:
                preds = (self._predictor or self.model.predict)(text)
            except ClassifierUnavailable as exc:
                warnings.append(str(exc))
        ctx = automotive_context(text)
        status, reasons = decide(preds, ctx, len(text.strip()))
        return DocVerdict(
            status=status, reasons=reasons,
            model_label=preds[0][0] if preds else None,
            model_confidence=round(preds[0][1], 4) if preds else None,
            model_top3=[(lbl, p) for lbl, p in (preds or [])[:3]],
            quote_probability=round(dict(preds).get(QUOTE_LABEL, 0.0), 4) if preds else None,
            context=asdict(ctx), extraction_method=extraction_method,
            text_chars=len(text.strip()), latency_ms=round((time.perf_counter() - t0) * 1000, 1),
            warnings=warnings,
        )

    def classify_file(self, path: str | Path) -> DocVerdict:
        try:
            ex = extract_text(path)
        except ExtractionError as exc:
            return DocVerdict(status=MANUAL_REVIEW, reasons=[f"Extraction impossible : {exc}"],
                              model_label=None, model_confidence=None, model_top3=[],
                              quote_probability=None, context={}, extraction_method=None,
                              text_chars=0, latency_ms=0.0, warnings=[str(exc)])
        return self.classify_text(ex.text, ex.method, ex.warnings)


_default: DocumentClassifierService | None = None
_default_lock = threading.Lock()


def get_service() -> DocumentClassifierService:
    global _default
    with _default_lock:
        if _default is None:
            _default = DocumentClassifierService()
        return _default
