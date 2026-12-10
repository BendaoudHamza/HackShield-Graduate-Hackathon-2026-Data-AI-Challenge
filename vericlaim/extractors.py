"""Structured extraction per document type, with a uniform output:

  {"doc_type", "file", "backend", "fields": {name: {"value", "confidence", "page", "method"}},
   "line_items": [...], "warnings": [...], "raw": {...}}

Backends are tried in order and the first that works is used:
  constat      : Qwen3-VL constat LoRA (GPU) -> NuExtract3 (CPU/GPU) -> local OCR + form layout (constat_ocr.py)
                 -> OCR keyword detection only
  devis        : NuExtract3 -> OCR + regex
  contract     : NuExtract3 -> text + regex
  registration : NuExtract3 -> OCR + regex
  identity     : NuExtract3 -> (nothing: human entry)

Confidence values are HEURISTIC (backend prior x format validity), not calibrated probabilities.
Missing values are null; nothing is ever guessed.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from .docai import BackendUnavailable, ConstatVLMBackend, NuExtractBackend

PRIOR = {"qwen3vl-constat-lora": 0.80, "nuextract3": 0.75, "ocr-layout": 0.60, "ocr-regex": 0.40, "text-regex": 0.70, "human": 1.0}

# ------------------------------------------------------------------ templates (NuExtract syntax)
_VEH = {"marque": "verbatim-string", "modele": "verbatim-string", "immatriculation": "verbatim-string",
        "assureur": "verbatim-string", "numero_police": "verbatim-string", "numero_attestation": "verbatim-string",
        "conducteur_nom": "verbatim-string", "conducteur_prenom": "verbatim-string",
        "numero_permis": "verbatim-string", "point_de_choc": "verbatim-string",
        "degats_apparents": "verbatim-string", "observations": "verbatim-string"}
TEMPLATES: dict[str, dict] = {
    "constat": {
        "type_formulaire": ["constat_amiable_maroc_23_cases", "constat_amiable_europeen_17_cases", "autre_document"],
        "date_accident": "date", "heure_accident": "time", "lieu": "verbatim-string",
        "blesses": ["oui", "non", "non_renseigne"], "vehicule_A": _VEH, "vehicule_B": _VEH,
        "cases_cochees_A": ["integer"], "cases_cochees_B": ["integer"],
        "nombre_cases_A": "integer", "nombre_cases_B": "integer",
        "signature_A": ["presente", "absente"], "signature_B": ["presente", "absente"],
        "croquis": ["present", "absent"], "cachet_assureur": ["present", "absent"],
    },
    "devis": {
        "type_document": ["devis_reparation_automobile", "facture", "autre"],
        "reference": "verbatim-string", "date_devis": "date",
        "garage": {"nom": "verbatim-string", "adresse": "verbatim-string", "telephone": "verbatim-string"},
        "destinataire": "verbatim-string",
        "vehicule": {"marque": "verbatim-string", "modele": "verbatim-string", "immatriculation": "verbatim-string",
                     "numero_chassis": "verbatim-string"},
        "lignes": [{"designation": "verbatim-string",
                    "operation": ["remplacement", "reparation", "peinture", "main_d_oeuvre", "autre"],
                    "quantite": "number", "prix_unitaire": "number", "montant": "number"}],
        "total_main_oeuvre": "number", "total_peinture": "number", "total_ht": "number", "tva": "number",
        "total_ttc": "number", "devise": ["MAD", "EUR", "autre"], "franchise": "number",
        "montant_en_lettres": "verbatim-string",
    },
    "contract": {
        "assureur": "verbatim-string", "numero_police": "verbatim-string", "souscripteur": "verbatim-string",
        "immatriculation": "verbatim-string", "date_effet": "date", "date_echeance": "date",
        "garanties": ["verbatim-string"], "exclusions": ["verbatim-string"],
        "franchise": {"montant": "number", "pourcentage": "number", "minimum": "number",
                      "garanties_concernees": ["verbatim-string"]},
        "plafond": "number", "delai_de_carence_jours": "integer", "documents_requis": ["verbatim-string"],
    },
    "registration": {
        "type_document": ["carte_grise", "autre"], "immatriculation": "verbatim-string", "marque": "verbatim-string",
        "modele": "verbatim-string", "numero_chassis": "verbatim-string", "proprietaire": "verbatim-string",
        "date_premiere_mise_en_circulation": "date",
    },
    "identity": {
        "type_document": ["cin", "permis_de_conduire", "passeport", "autre"], "nom": "verbatim-string",
        "prenom": "verbatim-string", "numero_document": "verbatim-string", "date_naissance": "date",
    },
}
INSTRUCTIONS = {
    "constat": ("Document : constat amiable d'accident automobile (formulaire marocain bilingue francais/arabe "
                "a 23 cases, ou europeen a 17 cases). cases_cochees_A / cases_cochees_B : numeros des cases de "
                "circonstances reellement cochees (croix visible) dans la colonne du vehicule. Laisser null tout "
                "champ vide ou illisible ; ne rien deviner. Les dates au format AAAA-MM-JJ."),
    "devis": ("Document : devis de reparation automobile d'un garage. Une ligne par prestation du tableau. "
              "Montants en nombres (7100.00 et non '7 100,00'). Ne rien inventer."),
    "contract": "Contrat ou conditions d'assurance automobile. N'extraire que ce qui est ecrit.",
}


# ------------------------------------------------------------------ helpers
def _norm(t: str) -> str:
    return unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()


def norm_plate(p: str | None) -> str | None:
    """Comparable licence plate: keep latin letters/digits; map common Arabic plate letters."""
    if not p:
        return None
    ar = {"أ": "A", "ا": "A", "ب": "B", "د": "D", "ه": "H", "و": "W", "ط": "T", "ج": "J"}
    s = "".join(ar.get(c, c) for c in str(p))
    s = re.sub(r"[^A-Za-z0-9]", "", s).upper()
    return s or None


def iso_date(v: Any) -> str | None:
    if not v:
        return None
    s = str(v).strip()
    for pat, order in ((r"(\d{4})-(\d{1,2})-(\d{1,2})", "ymd"), (r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", "dmy"),
                       (r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2})$", "dmy2")):
        m = re.search(pat, s)
        if m:
            a, b, c = (int(x) for x in m.groups())
            y, mo, d = (a, b, c) if order == "ymd" else (c if order == "dmy" else 2000 + c, b, a)
            try:
                return date(y, mo, d).isoformat()
            except ValueError:
                return None
    return None


def num(v: Any) -> float | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^\d,.\-]", "", str(v))
    if s.count(",") and s.count("."):
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif s.count(",") == 1 and len(s.split(",")[1]) in (1, 2):
        s = s.replace(",", ".")
    else:
        s = s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


@dataclass
class Extraction:
    doc_type: str
    file: str
    backend: str
    fields: dict[str, dict] = field(default_factory=dict)
    line_items: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    raw: dict | None = None
    latency_s: float | None = None
    detected_type: str | None = None  # what the document actually looks like

    def set(self, name: str, value: Any, conf: float, page: int | None = 1, method: str | None = None):
        if value in (None, "", [], {}):
            value, conf = None, 0.0
        self.fields[name] = {"value": value, "confidence": round(conf, 2), "page": page if value is not None else None,
                             "method": method or self.backend}

    def get(self, name: str) -> Any:
        return (self.fields.get(name) or {}).get("value")

    def to_dict(self) -> dict:
        return {"doc_type": self.doc_type, "detected_type": self.detected_type, "file": self.file,
                "backend": self.backend, "latency_s": self.latency_s, "fields": self.fields,
                "line_items": self.line_items, "warnings": self.warnings}


def _ocr_text(path: Path, langs: str = "fra") -> str:
    """OCR with 3x upscaling (phone photos / low-res scans)."""
    from .text_extract import ExtractionError, extract_text

    if path.suffix.lower() in (".txt", ".md") or path.suffix.lower() == ".pdf":
        try:
            ex = extract_text(path)
            if len(ex.text.strip()) > 40:
                return ex.text
        except ExtractionError:
            pass
    try:
        import io

        from PIL import Image, ImageFilter, ImageOps

        from . import ocr
        from .docai import document_images
        texts = []
        for _, png in document_images(path, 2):
            im = Image.open(io.BytesIO(png)).convert("L")
            if max(im.size) < 1400:
                im = im.resize((im.width * 3, im.height * 3), Image.LANCZOS)
            im = ImageOps.autocontrast(im).filter(ImageFilter.SHARPEN)
            txt, _ = ocr.ocr_text(im.convert("RGB"), langs)
            texts.append(txt)
        return "\n".join(texts)
    except Exception:  # noqa: BLE001 - OCR is best effort
        return ""


CONSTAT_KEYWORDS = ("constat amiable", "constat", "vehicule a", "vehicule b", "circonstances", "croquis",
                    "point de choc", "degats apparents", "a signer obligatoirement", "conducteur", "assure")
CONSTAT_AR = ("معاينة", "ودية", "اصطدام", "السائق")


def looks_like_constat(text: str) -> tuple[bool, int, list[str]]:
    t = _norm(text)
    hits = [k for k in CONSTAT_KEYWORDS if k in t] + [k for k in CONSTAT_AR if k in (text or "")]
    return len(hits) >= 3, len(hits), hits


LAYOUT_KEY_FIELDS = ("date_accident", "immatriculation_A", "immatriculation_B", "numero_police_A", "numero_police_B",
                     "marque_A", "marque_B", "conducteur_nom_A", "conducteur_nom_B")


def _constat_layout(path: Path):
    """OCR boxes + form layout. Returns ((fields, debug) | None, lines, engine)."""
    import io

    import numpy as np
    from PIL import Image

    from . import ocr
    from .constat_ocr import read_constat
    from .docai import document_images

    if path.suffix.lower() in (".png", ".jpg", ".jpeg"):
        im = Image.open(path).convert("RGB")  # full resolution: small hand-written values matter
        if max(im.size) > 2400:
            f = 2400 / max(im.size)
            im = im.resize((int(im.width * f), int(im.height * f)), Image.LANCZOS)
        elif max(im.size) < 1400:
            f = 1600 / max(im.size)
            im = im.resize((int(im.width * f), int(im.height * f)), Image.LANCZOS)
    else:
        _, png = document_images(path, 1)[0]
        im = Image.open(io.BytesIO(png)).convert("RGB")
    rgb = np.asarray(im)
    lines, engine = ocr.ocr_lines(rgb)
    if not lines:
        return None, [], engine
    return read_constat(rgb, lines), lines, engine


# ------------------------------------------------------------------ extractors
class Extractors:
    def __init__(self, nuextract: NuExtractBackend | None = None, constat_vlm: ConstatVLMBackend | None = None,
                 use_vlm: bool = True):
        self.nx = nuextract or NuExtractBackend()
        self.cv = constat_vlm or ConstatVLMBackend()
        self.use_vlm = use_vlm

    def status(self) -> dict:
        a, wa = self.nx.available()
        b, wb = self.cv.available()
        return {"nuextract3": {"available": a, "detail": wa}, "qwen3vl_constat_lora": {"available": b, "detail": wb}}

    def _nx(self, kind: str, path: Path) -> tuple[dict, dict] | None:
        if not self.use_vlm or path.suffix.lower() in (".txt", ".md"):
            return None  # plain text: the deterministic parser is exact and instant
        # (no availability gate: a cached extraction is reused even if the server is stopped;
        #  a stopped server fails fast with "connection refused" -> OCR fallback)
        if path.suffix.lower() == ".pdf" and kind != "constat":
            from .text_extract import ExtractionError, extract_text
            try:
                tx = extract_text(path)
                if tx.method == "pymupdf" and len(tx.text.strip()) > 80:  # digital PDF: send the text layer
                    return self.nx.extract(TEMPLATES[kind], text=tx.text[:12000], instructions=INSTRUCTIONS.get(kind))
            except ExtractionError:
                pass
        return self.nx.extract(TEMPLATES[kind], path, instructions=INSTRUCTIONS.get(kind))

    # ---- constat
    def constat(self, path: Path) -> Extraction:
        path = Path(path)
        ex = None
        errors = []
        if self.use_vlm and self.cv.available()[0]:
            try:
                data, meta = self.cv.extract(path)
                ex = self._from_lora(path, data, meta)
            except (BackendUnavailable, ValueError) as exc:
                errors.append(f"Qwen3-VL LoRA : {exc}")
        if ex is None:
            try:
                r = self._nx("constat", path)
                if r:
                    ex = self._from_nx_constat(path, *r)
            except BackendUnavailable as exc:
                errors.append(str(exc))
        layout, lines, engine = None, [], "none"
        try:
            layout, lines, engine = _constat_layout(path)
        except Exception as exc:  # noqa: BLE001 - layout reading is best effort
            errors.append(f"lecture OCR du formulaire : {type(exc).__name__}: {exc}")
        from .ocr import lines_to_text
        ocr = lines_to_text(lines) if lines else ""
        if len(ocr.strip()) < 40:
            ocr = _ocr_text(path, "fra+ara")
        is_c, score, hits = looks_like_constat(ocr)
        ocr_ok = len(ocr.strip()) >= 40  # empty text = OCR missing/failed, NOT proof that it is another document
        if ex is None and is_c and layout and sum(1 for k in LAYOUT_KEY_FIELDS if layout[0].get(k)) >= 3:
            ex = self._from_layout(path, layout[0], layout[1], engine)
        if ex is None:
            ex = Extraction("constat", path.name, "ocr-regex")
            ex.warnings.append("Aucun modele d'extraction disponible : seuls le type de document et la date lisible "
                               "sont verifies ; les champs doivent etre saisis/valides par un gestionnaire.")
            d = re.search(r"date\s*de\s*l.?accident[^\d]{0,20}(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})", _norm(ocr))
            ex.set("date_accident", iso_date(d.group(1)) if d else None, PRIOR["ocr-regex"])
            ex.detected_type = "constat_amiable" if is_c else ("autre_document" if ocr_ok else "illisible")
            if not ocr_ok:
                ex.warnings.append("OCR indisponible ou texte vide : pip install rapidocr_onnxruntime "
                                   "(ou Tesseract fra+ara). Impossible de dire si c'est un constat.")
        ex.warnings += errors
        ex.fields["_ocr_form_check"] = {"value": {"is_constat": is_c, "keyword_hits": score, "keywords": hits[:8],
                                                  "ocr_text_chars": len(ocr.strip())},
                                        "confidence": 1.0, "page": 1, "method": f"{engine}-keywords"}
        if ex.detected_type is None:
            ex.detected_type = "constat_amiable" if is_c else ("autre_document" if ocr_ok else "illisible")
        return ex

    def _from_layout(self, path: Path, d: dict, debug: dict, engine: str) -> Extraction:
        ex = Extraction("constat", path.name, "ocr-layout", raw={"fields": d, "layout": debug})
        p = PRIOR["ocr-layout"]
        ex.detected_type = "constat_amiable"
        ex.set("type_formulaire", "constat_amiable_maroc_23_cases", p)
        ex.set("numbering", "MA23", p)
        for k, v in d.items():
            conf = p * 0.75 if k.startswith(("cases_", "signature_")) else p  # ink detection is the weakest part
            ex.set(k, v, conf, 1, f"{engine}+layout")
        for side in ("A", "B"):
            if f"cases_{side}" in d and f"cases_{side}" not in ex.fields:
                ex.set(f"cases_{side}", [], p * 0.75, 1, f"{engine}+layout")
        ex.warnings.append(f"Constat lu par OCR local ({engine}) + mise en page du formulaire (sans LLM) : "
                           "champs a confirmer par le gestionnaire, cases cochees detectees par l'encre.")
        return ex

    def _from_nx_constat(self, path: Path, d: dict, meta: dict) -> Extraction:
        ex = Extraction("constat", path.name, "nuextract3", raw=d, latency_s=meta.get("latency_s"))
        p = PRIOR["nuextract3"]
        ft = d.get("type_formulaire")
        ex.detected_type = None if ft in (None, "autre_document") else "constat_amiable"
        ex.set("type_formulaire", ft, p)
        ex.set("numbering", "EU17" if ft == "constat_amiable_europeen_17_cases" else "MA23", p)
        ex.set("date_accident", iso_date(d.get("date_accident")), p if iso_date(d.get("date_accident")) else 0.2)
        for k in ("heure_accident", "lieu", "blesses", "signature_A", "signature_B", "croquis", "cachet_assureur"):
            ex.set(k, d.get(k), p)
        for side in ("A", "B"):
            v = d.get(f"vehicule_{side}") or {}
            for k, val in v.items():
                ex.set(f"{k}_{side}", val, p)
            boxes = [int(b) for b in (d.get(f"cases_cochees_{side}") or []) if str(b).isdigit()]
            ex.set(f"cases_{side}", sorted(set(boxes)), p * 0.8)  # checkbox reading is the weakest part
            ex.set(f"nb_cases_{side}", d.get(f"nombre_cases_{side}"), p)
        return ex

    def _from_lora(self, path: Path, d: dict, meta: dict) -> Extraction:
        ex = Extraction("constat", path.name, "qwen3vl-constat-lora", raw=d, latency_s=meta.get("latency_s"))
        p = PRIOR["qwen3vl-constat-lora"]
        ex.detected_type = "constat_amiable"
        ex.set("type_formulaire", "constat_amiable_europeen_17_cases", p)
        ex.set("numbering", "EU17", p)
        ex.warnings.append("LoRA entraine sur des constats europeens SYNTHETIQUES (17 cases) : si le formulaire "
                           "est marocain (23 cases), la numerotation des cases est a verifier.")
        ex.set("date_accident", iso_date(d.get("date_accident")), p)
        ex.set("heure_accident", d.get("heure_accident"), p)
        ex.set("lieu", d.get("lieu"), p)
        m = {"marque": "marque_vehicule", "immatriculation": "immat_vehicule", "assureur": "nom_societe_assurance",
             "numero_police": "no_contrat", "conducteur_nom": "nom_conducteur", "conducteur_prenom": "prenom_conducteur",
             "numero_permis": "no_permis_conducteur", "degats_apparents": "visible_damage",
             "observations": "mes_observations"}
        for side in ("A", "B"):
            for k, src in m.items():
                ex.set(f"{k}_{side}", d.get(f"{src}_{side}"), p)
            ex.set(f"cases_{side}", [i for i in range(1, 18) if d.get(f"case_{i}_{side}") is True], p)
            ex.set(f"nb_cases_{side}", d.get(f"nb_cases_{side}"), p)
            sig = d.get(f"signature_{side}")
            ex.set(f"signature_{side}", "presente" if sig else "absente", p)
        ex.set("croquis", "present" if d.get("croquis_") else "absent", p)
        return ex

    # ---- devis
    def devis(self, path: Path) -> Extraction:
        path = Path(path)
        errors = []
        try:
            r = self._nx("devis", path)
            if r:
                return self._from_nx_devis(path, *r)
        except BackendUnavailable as exc:
            errors.append(str(exc))
        ex = self._devis_regex(path)
        ex.warnings += errors
        return ex

    def _from_nx_devis(self, path: Path, d: dict, meta: dict) -> Extraction:
        ex = Extraction("devis", path.name, "nuextract3", raw=d, latency_s=meta.get("latency_s"))
        p = PRIOR["nuextract3"]
        ex.detected_type = {"devis_reparation_automobile": "devis", "facture": "facture"}.get(d.get("type_document"),
                                                                                             "autre_document")
        ex.set("reference", d.get("reference"), p)
        dd = iso_date(d.get("date_devis"))
        ex.set("date_devis", dd, p if dd else 0.0)
        g = d.get("garage") or {}
        for k in ("nom", "adresse", "telephone"):
            ex.set(f"garage_{k}", g.get(k), p)
        ex.set("destinataire", d.get("destinataire"), p)
        v = d.get("vehicule") or {}
        for k in ("marque", "modele", "immatriculation", "numero_chassis"):
            ex.set(f"vehicule_{k}", v.get(k), p)
        for k in ("total_main_oeuvre", "total_peinture", "total_ht", "tva", "total_ttc", "franchise"):
            ex.set(k, num(d.get(k)), p)
        ex.set("devise", d.get("devise"), p)
        ex.set("montant_en_lettres", d.get("montant_en_lettres"), p)
        for i, ln in enumerate(d.get("lignes") or [], 1):
            ex.line_items.append({"n": i, "designation": ln.get("designation"), "operation": ln.get("operation"),
                                  "quantite": num(ln.get("quantite")), "prix_unitaire": num(ln.get("prix_unitaire")),
                                  "montant": num(ln.get("montant")), "page": 1, "confidence": p})
        return ex

    def _devis_regex(self, path: Path) -> Extraction:
        text = _ocr_text(path)
        method = "text-regex" if path.suffix.lower() in (".txt", ".md") else "ocr-regex"
        if path.suffix.lower() == ".pdf":
            from .text_extract import ExtractionError, extract_text
            try:
                if extract_text(path).method == "pymupdf":
                    method = "text-regex"  # digital PDF: text layer, not OCR
            except ExtractionError:
                pass
        ex = Extraction("devis", path.name, method)
        p = PRIOR[method]
        t = _norm(text)
        ex.detected_type = "devis" if re.search(r"devis|estimate|quotation", t) else "autre_document"
        m = re.search(r"(total\s*t\.?t\.?c\.?|montant\s*total(\s*ttc)?)\s*[:=]?\s*([\d][\d\s.,]*)", t)
        ex.set("total_ttc", num(m.group(3)) if m else None, p)
        m = re.search(r"total\s*(hors\s*taxe|h\.?t\.?)\s*[:=]?\s*([\d][\d\s.,]*)", t)
        ex.set("total_ht", num(m.group(2)) if m else None, p)
        m = re.search(r"date\s*(du\s*devis)?\s*[:=]?\s*(\d{4}-\d{2}-\d{2}|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})", t)
        ex.set("date_devis", iso_date(m.group(2)) if m else None, p)
        m = re.search(r"zone\s*[:=]\s*([^\n]+)", t)
        ex.set("zone", m.group(1).strip() if m else None, p)
        m = re.search(r"immatriculation\s*[:=]?\s*([0-9]{1,6}\s*[-/ ]\s*[a-z]{1,2}\s*[-/ ]\s*[0-9]{1,2})", t)
        ex.set("vehicule_immatriculation", m.group(1).upper().replace(" ", "") if m else None, p)
        m = re.search(r"\b(mad|dh|dirhams|eur|euros?)\b", t)
        ex.set("devise", {"dh": "MAD", "dirhams": "MAD", "mad": "MAD"}.get(m.group(1), "EUR") if m else None, p)
        for line in text.splitlines():
            mm = re.match(r"\s*([A-Za-zÀ-ÿ'][^|\d]{2,60}?)[\s|]+(\d{1,2})[\s|]+([\d\s.,]{3,})[\s|]+([\d\s.,]{3,})\s*\|?\s*$",
                          line)
            if mm:
                ex.line_items.append({"n": len(ex.line_items) + 1, "designation": mm.group(1).strip(" |"),
                                      "operation": None, "quantite": num(mm.group(2)),
                                      "prix_unitaire": num(mm.group(3)), "montant": num(mm.group(4)), "page": 1,
                                      "confidence": round(p * 0.8, 2)})
        priced_rows = sum(1 for ln in text.splitlines() if len(re.findall(r"\d[\d\s.,]{2,}", ln)) >= 2)
        ex.fields["_table_detected"] = {"value": priced_rows >= 3, "confidence": 1.0, "page": 1, "method": method}
        if method == "ocr-regex":
            # OCR'd table rows are too unreliable to drive arithmetic checks: kept for display only.
            for li in ex.line_items:
                li["unverified_ocr"] = True
            ex.warnings.append("Extraction OCR de secours (faible fiabilite) : lignes non utilisees pour les controles "
                               "de calcul. Lancez le serveur NuExtract3 local pour une lecture structuree.")
        return ex

    # ---- contract / registration / identity
    def generic(self, kind: str, path: Path) -> Extraction:
        path = Path(path)
        ex = Extraction(kind, path.name, "none")
        try:
            r = self._nx(kind, path)
        except BackendUnavailable as exc:
            r = None
            ex.warnings.append(str(exc))
        if r:
            d, meta = r
            ex.backend, ex.raw, ex.latency_s = "nuextract3", d, meta.get("latency_s")
            flat = _flatten(d)
            for k, v in flat.items():
                if k.endswith(("date_effet", "date_echeance", "date_naissance", "date_premiere_mise_en_circulation")):
                    v = iso_date(v)
                ex.set(k, v, PRIOR["nuextract3"])
            ex.detected_type = d.get("type_document") or kind
            return ex
        text = _ocr_text(path)
        ex.backend = "text-regex" if path.suffix.lower() in (".txt", ".md", ".pdf") else "ocr-regex"
        p = PRIOR[ex.backend]
        t = _norm(text)
        if kind == "contract":
            m = re.search(r"franchise[^\d]{0,40}([\d\s.,]+)\s*(eur|euros|mad|dh|%)", t)
            if m:
                key = "franchise.pourcentage" if m.group(2) == "%" else "franchise.montant"
                ex.set(key, num(m.group(1)), p)
            elif re.search(r"sans\s+franchise|franchise\s*[:=]?\s*(neant|aucune|0\b)", t):
                ex.set("franchise.montant", 0.0, p)
            m = re.search(r"(police|contrat)\s*(n[o°]?|numero)?\s*[:=]?\s*([a-z0-9-]{5,})", t)
            ex.set("numero_police", m.group(3).upper() if m else None, p)
            dates = re.findall(r"(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})", t)
            ex.set("date_effet", iso_date(dates[0]) if dates else None, p)
            ex.set("date_echeance", iso_date(dates[1]) if len(dates) > 1 else None, p)
            ex.set("exclusions", [s.strip() for s in re.findall(r"(?:exclu[a-z]*)[^.\n]{5,160}", t)][:10], p)
        if kind == "registration":
            m = (re.search(r"(?:numero\s*d.?immatriculation|immatriculation)\s*[:=]?\s*(\d{1,6}\s*[-|/]?\s*[a-z]{1,2}\s*[-|/]?\s*\d{1,2})\b", t)
                 or re.search(r"\b(\d{1,6}\s*[-|/]\s*[a-z]{1,2}\s*[-|/]\s*\d{1,2})\b", t))
            ex.set("immatriculation", m.group(1).upper().replace(" ", "") if m else None, p)
            m = re.search(r"marque[\s:=.|-]*([a-z][a-z -]{1,20})", t)
            ex.set("marque", m.group(1).strip().upper() if m else None, p)
        ex.detected_type = kind
        ex.warnings.append("Extraction de secours sans modele : champs a valider par un gestionnaire.")
        return ex


def _flatten(d: Any, prefix: str = "") -> dict:
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            key = f"{prefix}.{k}" if prefix else k
            if isinstance(v, dict):
                out.update(_flatten(v, key))
            else:
                out[key] = v
    return out
