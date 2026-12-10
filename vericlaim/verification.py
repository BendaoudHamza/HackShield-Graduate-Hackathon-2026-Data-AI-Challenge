"""Cross-document verification engine (deterministic, explainable).

Inputs : human declaration + extracted constat / devis / contract / registration / identity
         + policy record + photo analysis.
Output : findings (category, severity, explanation, evidence with document/page/value/confidence,
         rule id, recommended action), per-category scores, overall score 0-100 and a status:
         VERIFIED | NEEDS_REVIEW | HIGH_RISK | INCOMPLETE.

A discrepancy is never called fraud: HIGH_RISK means "major contradictions, human investigation".
Weights and penalties live in config/scoring.json.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from . import bareme
from .config import ROOT
from .extractors import Extraction, iso_date, norm_plate
from .parts import PartRef, compatible, from_yolo, parse_part, parse_parts_list

SCORING_PATH = ROOT / "config" / "scoring.json"
COVERAGE_FOR_TYPE = {"collision": "collision_damage", "glass": "glass", "theft": "theft", "vandalism": "collision_damage"}


def load_config(path: Path = SCORING_PATH) -> dict:
    return json.loads(Path(path).read_text("utf-8"))


@dataclass
class ClaimBundle:
    claim_id: str
    declaration: dict[str, Any]  # human-entered
    constat: Extraction | None = None
    devis: Extraction | None = None
    contract: Extraction | None = None
    registration: Extraction | None = None
    identity: Extraction | None = None
    policy: dict | None = None
    photos: list[dict] = field(default_factory=list)  # vision.ViewResult.to_dict()


def ev(doc: str, fieldname: str, value: Any, conf: float | None = None, page: int | None = None) -> dict:
    return {"document": doc, "field": fieldname, "value": value, "confidence": conf, "page": page}


def fev(x: Extraction | None, name: str) -> dict:
    if x is None:
        return ev("absent", name, None)
    f = x.fields.get(name) or {}
    return ev(x.file, name, f.get("value"), f.get("confidence"), f.get("page"))


class Engine:
    def __init__(self, config: dict | None = None):
        self.cfg = config or load_config()
        self.R = self.cfg["rules"]

    def run(self, b: ClaimBundle) -> dict[str, Any]:
        self.F: list[dict] = []
        self.missing: list[str] = []
        self.b = b
        d = b.declaration
        self.third_party = bool(d.get("third_party"))
        self.side = self._insured_side()
        self._documents()
        self._constat()
        self._dates()
        self._identity()
        self._devis_vs_declared()
        self._visual()
        self._contract()
        self._financial()
        bar = self._bareme()
        return self._score(bar)

    # ------------------------------------------------------------ helpers
    def add(self, category, severity, rule, title, explanation, evidence, action):
        self.F.append({"id": f"F{len(self.F) + 1:02d}", "category": category, "severity": severity, "rule": rule,
                       "title": title, "explanation": explanation if isinstance(explanation, list) else [explanation],
                       "evidence": evidence, "action": action})

    def _insured_side(self) -> str | None:
        d, c = self.b.declaration, self.b.constat
        if d.get("insured_vehicle") in ("A", "B"):
            return d["insured_vehicle"]
        if not c:
            return None
        targets = {norm_plate(d.get("vehicle_plate")), norm_plate(self.b.devis.get("vehicule_immatriculation")) if self.b.devis else None}
        targets.discard(None)
        pol = (self.b.policy or {}).get("policy_id")
        for s in ("A", "B"):
            if norm_plate(c.get(f"immatriculation_{s}")) in targets:
                return s
            if pol and c.get(f"numero_police_{s}") and norm_plate(c.get(f"numero_police_{s}")) == norm_plate(pol):
                return s
        return None

    def _declared_parts(self) -> tuple[list[PartRef], dict]:
        c, s = self.b.constat, self.side
        if c and s:
            txt = " , ".join(str(c.get(k) or "") for k in (f"point_de_choc_{s}", f"degats_apparents_{s}")
                             if not str(c.get(k) or "").strip().isdigit())
            parts = parse_parts_list(txt)
            if parts:
                confs = [(c.fields.get(k) or {}).get("confidence") or 0 for k in (f"point_de_choc_{s}", f"degats_apparents_{s}")]
                return parts, ev(c.file, f"point_de_choc_{s} / degats_apparents_{s}", txt.strip(" ,"), max(confs), 1)
        area = self.b.declaration.get("damaged_area")
        if area:
            return parse_parts_list(area), ev("declaration", "damaged_area", area, 1.0)
        return [], ev("absent", "zone declaree", None)

    def _devis_parts(self) -> list[tuple[PartRef, dict]]:
        x = self.b.devis
        if not x:
            return []
        out = []
        for li in x.line_items:
            if li.get("unverified_ocr"):
                continue
            p = parse_part(li.get("designation") or "")
            if p:
                out.append((p, li))
        if not out and x.get("zone"):
            for p in parse_parts_list(x.get("zone")):
                out.append((p, {"designation": x.get("zone"), "n": 0, "page": 1, "confidence": x.fields["zone"]["confidence"]}))
        return out

    def _photo_parts(self) -> list[tuple[PartRef, dict, str]]:
        out = []
        for v in self.b.photos:
            for det in v.get("detections", []):
                thr = self.R["min_photo_confidence"] if det.get("agreement") else \
                    self.R.get("min_photo_confidence_single_model", 0.5)
                if det.get("confidence", 0) < thr:
                    continue  # not enough visual evidence to say this part is damaged
                p = from_yolo(det["part"]) if det.get("part") else parse_part(det.get("location") or "")
                if p:
                    out.append((p, det, v.get("file", "photo")))
        return out

    # ------------------------------------------------------------ checks
    def _documents(self):
        b, d = self.b, self.b.declaration
        need_constat = self.R["constat_required_always"] or (self.R["constat_required_when_third_party"] and self.third_party)
        if need_constat and b.constat is None:
            self.missing.append("constat")
            self.add("documents", "critical", "DOC-01", "Constat amiable manquant",
                     ["Accident declare avec un autre vehicule : le constat amiable est obligatoire.",
                      "Aucune information du constat n'est supposee a partir de la saisie manuelle."],
                     [ev("declaration", "third_party", True, 1.0)], "Demander le constat amiable signe par les deux conducteurs.")
        if d.get("incident_type") in self.R["estimate_required_for"] and b.devis is None:
            self.missing.append("devis")
            self.add("documents", "critical", "DOC-02", "Devis de reparation manquant",
                     "Aucun devis de garage fourni : impossible de verifier le montant.", [], "Demander le devis du garage.")
        if self.R["photo_required"] and not b.photos:
            self.add("documents", "major", "DOC-03", "Aucune photo du vehicule",
                     "Les dommages ne peuvent pas etre verifies visuellement.", [], "Demander au moins une photo nette du dommage.")

    def _constat(self):
        c = self.b.constat
        if c is None:
            return
        chk = (c.fields.get("_ocr_form_check") or {}).get("value") or {}
        if c.detected_type == "illisible":
            self.add("constat", "major", "CON-02", "Constat non lisible automatiquement",
                     ["Aucun texte n'a pu etre lu (OCR indisponible ou image illisible).",
                      "Le systeme ne conclut PAS que ce n'est pas un constat : verification manuelle."],
                     [ev(c.file, "_ocr_form_check", chk, 1.0, 1)], "Verifier le constat a la main (ou installer Tesseract / lancer NuExtract3).")
            return
        if c.detected_type != "constat_amiable" and not chk.get("is_constat"):
            self.add("constat", "critical", "CON-01", "Le document fourni n'est pas un constat amiable",
                     [f"Type detecte : {c.detected_type}.", f"Mots-cles du formulaire trouves : {chk.get('keyword_hits', 0)}."],
                     [ev(c.file, "type", c.detected_type, None, 1)], "Demander le vrai constat amiable.")
            return
        if c.backend == "ocr-regex":
            self.add("constat", "major", "CON-02", "Constat non lisible automatiquement",
                     ["Le document ressemble a un constat (mots-cles : " + ", ".join(chk.get("keywords", [])[:5]) + ").",
                      "Aucun modele d'extraction disponible ou lecture impossible : champs non verifies."],
                     [ev(c.file, "_ocr_form_check", chk, 1.0, 1)], "Saisie / verification manuelle des champs du constat.")
            return
        s = self.side
        if s is None:
            self.add("constat", "major", "CON-03", "Vehicule assure non identifie dans le constat",
                     "Ni l'immatriculation ni le numero de police ne permettent de savoir si l'assure est A ou B.",
                     [fev(c, "immatriculation_A"), fev(c, "immatriculation_B")], "Indiquer si l'assure est le vehicule A ou B.")
            s = "A"
        mand = ["date_accident", "lieu", f"immatriculation_{s}", f"assureur_{s}", f"numero_police_{s}",
                f"conducteur_nom_{s}"]
        miss = [m for m in mand if c.get(m) in (None, "")]
        if not c.get(f"cases_{s}") and c.get(f"nb_cases_{s}") in (None, "", 0, "0"):
            miss.append(f"circonstances_{s}")
        if not (c.get(f"point_de_choc_{s}") or c.get(f"degats_apparents_{s}")):
            miss.append(f"degats_{s}")
        if miss:
            sev = "major" if len(miss) >= 3 else "minor"
            self.add("constat", sev, "CON-04", f"Constat incomplet ({len(miss)} champ(s) obligatoire(s) vide(s))",
                     ["Champs vides ou illisibles : " + ", ".join(miss) + "."], [fev(c, m) for m in miss[:6]],
                     "Completer le constat ou faire confirmer les champs par l'assure.")
        sigs = [x for x in ("A", "B") if c.get(f"signature_{x}") != "presente"]
        if sigs:
            sev = self.R.get("signature_check_severity", "minor")
            self.add("constat", sev, "CON-05", "Signature(s) non detectee(s) sur le constat",
                     [f"Signature absente ou non detectee : vehicule(s) {', '.join(sigs)}. Le constat doit etre signe par les deux conducteurs.",
                      "La detection automatique des signatures est peu fiable (voir results/eval/DOCAI_REPORT.md) : verification visuelle."],
                     [fev(c, f"signature_{x}") for x in sigs], "Obtenir le constat signe par les deux conducteurs.")
        for x in ("A", "B"):
            n, cases = c.get(f"nb_cases_{x}"), c.get(f"cases_{x}") or []
            try:
                n = int(n) if n not in (None, "") else None
            except (TypeError, ValueError):
                n = None
            max_boxes = 17 if c.get("numbering") == "EU17" else 23
            if n == max_boxes:
                n = None  # model read the printed form total, not the driver's count
            if n is not None and cases and n != len(cases):
                self.add("constat", "major", "CON-06", f"Nombre de cases incoherent (vehicule {x})",
                         [f"Nombre de cases indique : {n} ; cases cochees lues : {len(cases)} ({cases}).",
                          "Possible ajout de croix apres signature, ou erreur de lecture du modele."],
                         [fev(c, f"nb_cases_{x}"), fev(c, f"cases_{x}")], "Comparer avec l'exemplaire de l'autre conducteur.")

    def _dates(self):
        b, d, c, x = self.b, self.b.declaration, self.b.constat, self.b.devis
        today = date.today().isoformat()
        acc_c = c.get("date_accident") if c else None
        acc_d = iso_date(d.get("incident_date"))
        acc = acc_c or acc_d
        if c and c.backend != "ocr-regex" and not acc_c:
            self.add("dates", "major", "DAT-01", "Date de l'accident absente du constat", "Constat incomplet : date illisible ou vide.",
                     [fev(c, "date_accident")], "Faire preciser la date de l'accident.")
        if acc_c and acc_d and acc_c != acc_d:
            self.add("dates", "major", "DAT-02", "Date de l'accident differente entre constat et declaration",
                     [f"Constat : {acc_c} ; declaration : {acc_d}."], [fev(c, "date_accident"), ev("declaration", "incident_date", acc_d, 1.0)],
                     "Verifier la bonne date aupres de l'assure.")
        for label, val, src in (("accident", acc, "constat/declaration"), ("devis", x.get("date_devis") if x else None, "devis")):
            if val and val > today:
                self.add("dates", "critical", "DAT-03", f"Date {label} impossible (dans le futur)", f"{label} : {val} > aujourd'hui ({today}).",
                         [ev(src, f"date_{label}", val)], "Verifier le document ; possible erreur ou falsification.")
        est = x.get("date_devis") if x else None
        if x and not est:
            self.add("dates", "major", "DAT-04", "Date du devis absente", "Devis incomplet : date d'emission non trouvee.",
                     [fev(x, "date_devis")], "Demander un devis date au garage.")
        if acc and est:
            delta = (date.fromisoformat(est) - date.fromisoformat(acc)).days
            if delta < 0:
                self.add("dates", "critical", "DAT-05", "Devis anterieur a l'accident",
                         [f"Accident : {acc} ; devis emis le {est} ({-delta} jour(s) AVANT).",
                          "Un devis ne peut normalement pas chiffrer un dommage qui n'existe pas encore.",
                          "Ce n'est pas une preuve de fraude (erreur de date possible)."],
                         [fev(c, "date_accident") if acc_c else ev("declaration", "incident_date", acc, 1.0), fev(x, "date_devis")],
                         "Demander des explications au garage et transmettre en revue.")
            elif delta > self.R["estimate_late_days"]:
                self.add("dates", "minor", "DAT-06", "Devis tres tardif", f"Devis emis {delta} jours apres l'accident.",
                         [fev(x, "date_devis")], "Verifier que le devis concerne bien ce sinistre.")
        q = iso_date(d.get("quotation_date"))
        for src, a_ in (("declaration", acc_d), ("constat", acc_c)):
            if q and a_ and q < a_:
                self.add("dates", "critical", "DAT-07", "Date du devis saisie anterieure a l'accident",
                         f"Saisie humaine : devis du {q} ; accident du {a_} ({src}).",
                         [ev("declaration", "quotation_date", q, 1.0), ev(src, "date_accident", a_)],
                         "Verifier la saisie et le devis original.")
                break
        if q and est and q != est:
            self.add("dates", "minor", "DAT-08", "Date du devis saisie differente de celle lue", f"Saisie : {q} ; document : {est}.",
                     [ev("declaration", "quotation_date", q, 1.0), fev(x, "date_devis")], "Corriger la saisie ou verifier le document.")
        pol = b.policy or {}
        frm = (b.contract.get("date_effet") if b.contract else None) or pol.get("effective_from")
        to = (b.contract.get("date_echeance") if b.contract else None) or pol.get("effective_to")
        if acc and frm and to and not (frm <= acc <= to):
            self.add("dates", "critical", "DAT-09", "Accident hors periode de validite du contrat", f"Accident {acc} ; contrat {frm} - {to}.",
                     [ev("contrat/police", "periode", f"{frm} - {to}", 1.0)], "Refus probable : verifier les dates de garantie.")
        self.acc = acc

    def _identity(self):
        b, d, c, x, r = self.b, self.b.declaration, self.b.constat, self.b.devis, self.b.registration
        s = self.side or "A"
        plates = []
        if d.get("vehicle_plate"):
            plates.append(("declaration", "vehicle_plate", d["vehicle_plate"], 1.0, None))
        if c and c.get(f"immatriculation_{s}"):
            f = c.fields[f"immatriculation_{s}"]
            plates.append((c.file, f"immatriculation_{s}", f["value"], f["confidence"], f["page"]))
        if x and x.get("vehicule_immatriculation"):
            f = x.fields["vehicule_immatriculation"]
            plates.append((x.file, "vehicule_immatriculation", f["value"], f["confidence"], f["page"]))
        if r and r.get("immatriculation"):
            f = r.fields["immatriculation"]
            plates.append((r.file, "immatriculation", f["value"], f["confidence"], f["page"]))
        vals = {norm_plate(p[2]) for p in plates}
        if len(vals) > 1:
            self.add("identity", "critical" if len(plates) >= 3 else "major", "IDN-01", "Immatriculations differentes selon les documents",
                     [f"{p[0]} : {p[2]}" for p in plates] + ["Les documents pourraient ne pas concerner le meme vehicule (ou erreur de lecture)."],
                     [ev(*p[:2], p[2], p[3], p[4]) for p in plates], "Verifier la carte grise et l'immatriculation sur les photos.")
        brands = []
        for src, name, val in (("declaration", "vehicle_model", d.get("vehicle_model")),
                               (c.file if c else None, f"marque_{s}", c.get(f"marque_{s}") if c else None),
                               (x.file if x else None, "vehicule_marque", x.get("vehicule_marque") if x else None),
                               (r.file if r else None, "marque", r.get("marque") if r else None)):
            if val and src:
                brands.append((src, name, str(val)))
        words = [set(w for w in _words(v) if len(w) >= 3 and not w.isdigit()) for _, _, v in brands]
        words = [w for w in words if w]
        if len(words) >= 2 and not set.intersection(*words):
            self.add("identity", "major", "IDN-02", "Marque / modele incoherents",
                     [f"{s_} : {v}" for s_, _, v in brands], [ev(s_, n, v) for s_, n, v in brands],
                     "Verifier la carte grise.")
        idn = b.identity
        if c and idn and idn.get("nom") and c.get(f"conducteur_nom_{s}"):
            if _words(idn.get("nom")) and not set(_words(idn.get("nom"))) & set(_words(c.get(f"conducteur_nom_{s}"))):
                self.add("identity", "major", "IDN-03", "Conducteur du constat different de la piece d'identite",
                         [f"Constat : {c.get(f'conducteur_nom_{s}')} ; piece d'identite : {idn.get('nom')}."],
                         [fev(c, f"conducteur_nom_{s}"), fev(idn, "nom")], "Verifier l'identite du conducteur.")
        pol_no = (b.contract.get("numero_police") if b.contract else None) or (b.policy or {}).get("policy_id")
        if c and c.get(f"numero_police_{s}") and pol_no and norm_plate(c.get(f"numero_police_{s}")) != norm_plate(pol_no):
            self.add("identity", "major", "IDN-04", "Numero de police du constat different du contrat",
                     f"Constat : {c.get(f'numero_police_{s}')} ; contrat : {pol_no}.", [fev(c, f"numero_police_{s}"), ev("contrat", "numero_police", pol_no)],
                     "Verifier l'attestation d'assurance.")
        ins = b.contract.get("assureur") if b.contract else None
        if c and ins and c.get(f"assureur_{s}") and not set(_words(ins)) & set(_words(c.get(f"assureur_{s}"))):
            self.add("identity", "minor", "IDN-05", "Assureur du constat different du contrat",
                     f"Constat : {c.get(f'assureur_{s}')} ; contrat : {ins}.", [fev(c, f"assureur_{s}"), fev(b.contract, "assureur")],
                     "Verifier l'attestation d'assurance.")

    def _devis_vs_declared(self):
        x = self.b.devis
        if not x:
            return
        if x.detected_type not in ("devis", None):
            self.add("devis", "critical", "DEV-01", "Le document fourni n'est pas un devis de reparation",
                     f"Type detecte : {x.detected_type}.", [ev(x.file, "type", x.detected_type)], "Demander le devis du garage.")
            return
        table = (x.fields.get("_table_detected") or {}).get("value")
        if x.backend == "ocr-regex" and table and not [li for li in x.line_items if not li.get("unverified_ocr")]:
            self.add("devis", "major", "DEV-02", "Lignes du devis non lisibles automatiquement",
                     "Extraction de secours : prestations non verifiees piece par piece.", [ev(x.file, "lignes", None)],
                     "Lancer NuExtract3 local ou verifier manuellement les lignes.")
        declared, dsrc = self._declared_parts()
        self.declared = declared
        dparts = self._devis_parts()
        if not declared:
            if dparts:
                self.add("devis", "minor", "DEV-03", "Zone endommagee non declaree : comparaison devis impossible",
                         "Ni le constat ni la declaration n'indiquent la zone du choc.", [dsrc], "Faire preciser le point de choc.")
            return
        groups: dict[str, list] = {}
        for p, li in dparts:
            verdicts = [compatible(dp, p) for dp in declared]
            best = "match" if "match" in verdicts else ("adjacent" if "adjacent" in verdicts else
                   ("unknown" if "unknown" in verdicts else verdicts[0]))
            if best == "adjacent" and p.canonical in {dp.canonical for dp in declared}:
                continue
            groups.setdefault(best, []).append((p, li))
        decl = ", ".join(d.describe() for d in declared)
        spec = {
            "zone_conflict": ("critical", "DEV-04", "Devis : reparation sur une zone opposee au choc declare",
                              "Aucune justification fournie pour ces pieces.",
                              "Demander une justification au garage et transmettre en revue humaine."),
            "side_conflict": ("major", "DEV-05", "Devis : reparation du mauvais cote du vehicule", None,
                              "Demander une justification au garage."),
            "unrelated": ("major", "DEV-06", "Devis : reparation mecanique sans lien explique avec le choc", None,
                          "Demander un rapport technique justifiant cette reparation."),
            "adjacent": ("minor", "DEV-07", "Devis : piece(s) voisine(s) non declaree(s) (operations secondaires possibles)",
                         "Peut etre necessaire (operation secondaire) ; a justifier, ce n'est pas un indice de fraude.",
                         "Verifier avec l'expert."),
        }
        for verdict, items in groups.items():
            if verdict not in spec:
                continue
            sev, rule, title, note, action = spec[verdict]
            lines = [f"Ligne {li.get('n')} : '{li.get('designation')}' -> {p.describe()}" for p, li in items]
            expl = [f"Dommage declare : {decl}."] + lines + ([note] if note else [])
            evi = [dsrc] + [ev(x.file, f"ligne {li.get('n')}", li.get("designation"), li.get("confidence"), li.get("page"))
                            for _, li in items]
            self.add("devis", sev, rule, title, expl, evi, action)
        unpriced = [dp.describe() for dp in declared
                    if dparts and not any(compatible(dp, p) in ("match", "adjacent") for p, _ in dparts)]
        if unpriced:
            self.add("devis", "info", "DEV-08", "Dommage declare non chiffre dans le devis",
                     f"Declare mais absent du devis : {', '.join(unpriced)}.", [dsrc], "Aucune (information).")

    def _visual(self):
        photos = self._photo_parts()
        declared = getattr(self, "declared", None) or self._declared_parts()[0]
        dparts = self._devis_parts()
        if self.b.photos and not photos:
            self.add("visual", "minor", "VIS-01", "Aucun dommage localise avec assez de confiance sur les photos",
                     "Le systeme ne conclut pas qu'une piece est endommagee sans preuve visuelle suffisante.",
                     [ev(v.get("file"), "detections", len(v.get("detections", []))) for v in self.b.photos], "Demander une photo plus proche / nette.")
            return
        if not photos:
            return
        seen = ", ".join(sorted({f"{p.describe()} ({d.get('damage_label')}, {d.get('confidence')})" for p, d, _ in photos}))
        pev = [ev(f, "detection", f"{d.get('damage_label')} sur {p.describe()}", d.get("confidence")) for p, d, f in photos[:4]]
        if declared:
            ok = any(compatible(dp, p) in ("match", "adjacent") for dp in declared for p, _, _ in photos)
            if not ok:
                self.add("visual", "major", "VIS-02", "Photos incoherentes avec le dommage declare",
                         [f"Declare : {', '.join(d.describe() for d in declared)}.", f"Vu sur les photos : {seen}."], pev,
                         "Demander des photos du point de choc declare.")
        bad = [(p, li) for p, li in dparts
               if not any(compatible(p, q) in ("match", "adjacent") for q, _, _ in photos)
               and any(compatible(p, q) == "zone_conflict" for q, _, _ in photos)]
        if bad:
            self.add("visual", "major", "VIS-03", "Devis : pieces non visibles endommagees, les photos montrent l'autre extremite",
                     [f"Devis : " + ", ".join(f"'{li.get('designation')}'" for _, li in bad) + ".", f"Photos : {seen}."],
                     pev + [ev(self.b.devis.file, f"ligne {li.get('n')}", li.get("designation"), li.get("confidence"),
                               li.get("page")) for _, li in bad],
                     "Demander des photos de ces pieces ou une expertise.")

    def _contract(self):
        b, d = self.b, self.b.declaration
        itype = d.get("incident_type")
        cov = (b.policy or {}).get("coverage") or []
        gar = " ".join(map(str, b.contract.get("garanties") or [])) if b.contract else ""
        need = COVERAGE_FOR_TYPE.get(itype)
        if itype == "mechanical_failure" or (cov and need and need not in cov and not gar):
            self.add("contract", "critical", "CTR-01", "Type de sinistre non couvert par le contrat",
                     [f"Type declare : {itype} ; garanties : {', '.join(cov) or gar or 'inconnues'}.",
                      "Clause d'exclusion C-02 (panne mecanique)" if itype == "mechanical_failure" else "Garantie absente du contrat."],
                     [ev("police", "coverage", cov, 1.0)], "Refus probable : confirmer avec la clause du contrat.")
        excl = (b.contract.get("exclusions") or []) if b.contract else []
        text = " ".join(str(v) for v in (d.get("description"), *(li.get("designation") for li in (b.devis.line_items if b.devis else []))))
        for e in excl:
            ew = set(w for w in _words(e) if len(w) > 5)
            hit = ew & set(_words(text))
            if len(hit) >= 2:
                self.add("contract", "major", "CTR-02", "Possible exclusion contractuelle",
                         [f"Exclusion du contrat : '{e}'.", f"Termes communs : {', '.join(sorted(hit))}."],
                         [fev(b.contract, "exclusions")], "Verifier l'exclusion avec le gestionnaire.")
        car = b.contract.get("delai_de_carence_jours") if b.contract else None
        eff = b.contract.get("date_effet") if b.contract else None
        if car and eff and getattr(self, "acc", None):
            if (date.fromisoformat(self.acc) - date.fromisoformat(eff)).days < int(car):
                self.add("contract", "major", "CTR-03", "Sinistre pendant le delai de carence",
                         f"Effet {eff} + {car} jours > accident {self.acc}.", [fev(b.contract, "delai_de_carence_jours")], "Verifier la garantie.")

    def _financial(self):
        b, d, x = self.b, self.b.declaration, self.b.devis
        tol = self.R["math_tolerance"]
        self.franchise = {"state": "unverifiable", "explanation": "Information de franchise indisponible."}
        if x and x.backend == "ocr-regex":
            x = None  # OCR fallback: no arithmetic on unreliable numbers (DEV-02 already asks for a manual check)
        if x:
            for li in x.line_items:
                q, u, m = li.get("quantite"), li.get("prix_unitaire"), li.get("montant")
                if q and u and m and abs(q * u - m) > max(1.0, tol * m):
                    self.add("financial", "minor", "FIN-01", f"Ligne {li['n']} du devis : quantite x prix != montant",
                             f"'{li.get('designation')}' : {q:g} x {u:g} = {q * u:g} != {m:g}.",
                             [ev(x.file, f"ligne {li['n']}", li.get("designation"), li.get("confidence"), li.get("page"))], "Faire corriger le devis.")
            s = sum(li["montant"] for li in x.line_items if li.get("montant"))
            ht, tva, ttc = x.get("total_ht"), x.get("tva"), x.get("total_ttc")
            ref = ht or (ttc if not tva else None)
            if x.line_items and ref and abs(s - ref) > max(1.0, tol * ref):
                self.add("financial", "major", "FIN-02", "Somme des lignes differente du total du devis",
                         [f"Somme des lignes : {s:,.2f} ; total {'HT' if ht else 'TTC'} : {ref:,.2f} ; ecart {s - ref:+,.2f}."],
                         [fev(x, "total_ht" if ht else "total_ttc")], "Demander au garage de corriger le devis.")
            if ht and ttc and tva is not None and abs(ht + tva - ttc) > max(1.0, tol * ttc):
                self.add("financial", "major", "FIN-03", "Total HT + TVA != Total TTC",
                         f"{ht:,.2f} + {tva:,.2f} = {ht + tva:,.2f} != {ttc:,.2f}.", [fev(x, "total_ttc")], "Faire corriger le devis.")
        claimed = d.get("claimed_amount")
        cur_c = (d.get("currency") or "EUR").upper()
        base = (x.get("total_ttc") or x.get("total_ht")) if x else None
        cur_x = (x.get("devise") or cur_c) if x else cur_c
        if claimed and base and cur_c == cur_x and claimed > base * (1 + self.R["amount_tolerance"]):
            self.add("financial", "major", "FIN-04", "Montant reclame superieur au devis",
                     f"Reclame : {claimed:,.2f} {cur_c} ; devis : {base:,.2f} {cur_x}.", [ev("declaration", "claimed_amount", claimed, 1.0), fev(x, "total_ttc")],
                     "Aligner la demande sur le devis.")
        if claimed and base and cur_c != cur_x:
            self.add("financial", "minor", "FIN-05", "Devises differentes : comparaison des montants impossible",
                     f"Declaration en {cur_c}, devis en {cur_x}.", [ev("declaration", "currency", cur_c), fev(x, "devise")],
                     "Harmoniser la devise.")
        # --- franchise (deductible)
        fr, fsrc = None, None
        if b.contract and (b.contract.get("franchise.montant") is not None or b.contract.get("franchise.pourcentage")):
            if b.contract.get("franchise.montant") is not None:
                fr, fsrc = float(b.contract.get("franchise.montant")), f"contrat {b.contract.file}"
            else:
                pct = float(b.contract.get("franchise.pourcentage"))
                if base:
                    fr = max(base * pct / 100, float(b.contract.get("franchise.minimum") or 0))
                    fsrc = f"contrat {b.contract.file} ({pct:g} %)"
        elif b.policy and b.policy.get("deductible_eur") is not None:
            fr, fsrc = float(b.policy["deductible_eur"]), f"police {b.policy['policy_id']} (clause C-05)"
            fr_cur = "EUR"
            amounts_cur = cur_x if base else cur_c
            if fr and amounts_cur != fr_cur:
                self.franchise = {"state": "unverifiable", "amount": fr, "currency": fr_cur, "source": fsrc,
                                  "explanation": f"Franchise de {fr:g} {fr_cur} au contrat, montants du dossier en "
                                                 f"{amounts_cur} : aucune conversion n'est inventee, calcul a faire par le gestionnaire."}
                return
        if fr is None:
            self.franchise = {"state": "unverifiable", "explanation": "Aucun contrat ni police ne precise la franchise."}
            return
        if fr == 0:
            self.franchise = {"state": "not_applicable", "amount": 0, "source": fsrc,
                              "explanation": "Le contrat ne prevoit pas de franchise : aucune penalite."}
            return
        if not (claimed or base):
            self.franchise = {"state": "unverifiable", "amount": fr, "source": fsrc, "explanation": "Montants inconnus."}
            return
        same_cur = cur_x == cur_c
        gross = base if (base and same_cur) else claimed
        expected = max(gross - fr, 0)
        requested = d.get("requested_reimbursement")  # what the claimant / garage asks the insurer to pay
        declared_fr = x.get("franchise") if x else None
        if declared_fr is not None and abs(float(declared_fr) - fr) <= 1:
            self.franchise = {"state": "correctly_declared", "amount": fr, "source": fsrc, "expected_reimbursement": expected,
                              "explanation": f"Franchise de {fr:g} mentionnee sur le devis, conforme au contrat."}
        elif declared_fr is not None:
            self.franchise = {"state": "required_missing", "amount": fr, "source": fsrc, "expected_reimbursement": expected,
                              "explanation": f"Le devis mentionne une franchise de {float(declared_fr):g} au lieu de {fr:g}."}
            self.add("financial", "major", "FIN-07", "Franchise du devis differente du contrat",
                     [f"Devis : {float(declared_fr):g} ; contrat : {fr:g} ({fsrc})."], [fev(x, "franchise"), ev(fsrc, "franchise", fr, 1.0)],
                     "Recalculer le remboursement selon le contrat.")
        elif requested is not None and abs(requested - expected) <= max(1, 0.01 * expected):
            self.franchise = {"state": "correctly_declared", "amount": fr, "source": fsrc, "expected_reimbursement": expected,
                              "explanation": f"Remboursement demande {requested:g} = {gross:g} - franchise {fr:g}."}
        elif requested is not None and abs(requested - gross) <= max(1, 0.01 * gross):
            self.franchise = {"state": "required_missing", "amount": fr, "source": fsrc, "expected_reimbursement": expected,
                              "explanation": f"Le contrat prevoit {fr:g} de franchise mais la demande ({requested:g}) ne la deduit pas."}
            self.add("financial", "major", "FIN-06", "Franchise contractuelle non deduite",
                     [f"Le contrat prevoit une franchise de {fr:g} ({fsrc}).",
                      f"Le devis et la demande de remboursement ({requested:g}) ne tiennent pas compte de ce montant.",
                      f"Remboursement attendu : {gross:g} - {fr:g} = {expected:g}."],
                     [ev("declaration", "requested_reimbursement", requested, 1.0), ev(fsrc, "franchise", fr, 1.0)],
                     "Recalculer le remboursement selon le contrat.")
        else:
            self.franchise = {"state": "unverifiable", "amount": fr, "source": fsrc,
                              "expected_reimbursement": expected,
                              "explanation": (f"Franchise de {fr:g} requise par le contrat ; aucune demande de remboursement "
                                              f"explicite a controler. VeriClaim l'applique : {gross:g} - {fr:g} = {expected:g}.")}

    def _bareme(self) -> dict | None:
        c = self.b.constat
        if not c or c.backend == "ocr-regex":
            return None
        n = c.get("numbering") or "MA23"
        ka = bareme.boxes_to_keys(c.get("cases_A") or [], n)
        kb = bareme.boxes_to_keys(c.get("cases_B") or [], n)
        r = bareme.resolve(ka, kb, boxes_reliable=False).to_dict()
        r["insured_vehicle"] = self.side
        r["numbering"] = n
        if r["needs_human"]:
            self.add("constat", "info", "BAR-01", "Proposition de partage de responsabilite (a confirmer)",
                     r["reasons"], [fev(c, "cases_A"), fev(c, "cases_B")], "Le gestionnaire applique le bareme CID par analogie.")
        return r

    # ------------------------------------------------------------ scoring
    def _score(self, bar) -> dict:
        w, pen, th = self.cfg["weights"], self.cfg["severity_penalty"], self.cfg["status_thresholds"]
        cats = {k: 1.0 for k in w}
        for f in self.F:
            cats[f["category"]] = max(0.0, cats[f["category"]] - pen[f["severity"]])
        if "constat" in self.missing:
            cats["constat"] = 0.0
        if "devis" in self.missing:
            cats["devis"] = cats["financial"] = 0.0
        total = sum(w.values())
        score = round(100 * sum(w[k] * cats[k] for k in w) / total, 1)
        crit = [f for f in self.F if f["severity"] == "critical" and not f["rule"].startswith("DOC")]
        major = [f for f in self.F if f["severity"] == "major"]
        if self.missing:
            status = "INCOMPLETE"
        elif crit or score < th["high_risk_max_score"]:
            status = "HIGH_RISK"
        elif major or score < th["verified_min_score"]:
            status = "NEEDS_REVIEW"
        else:
            status = "VERIFIED"
        order = {"critical": 0, "major": 1, "minor": 2, "info": 3}
        self.F.sort(key=lambda f: order[f["severity"]])
        actions = []
        for f in self.F:
            if f["severity"] != "info" and f["action"] not in actions:
                actions.append(f["action"])
        return {
            "claim_id": self.b.claim_id, "status": status, "score": score,
            "category_scores": {k: round(100 * v) for k, v in cats.items()},
            "critical_alerts": [f for f in self.F if f["severity"] == "critical"],
            "findings": self.F, "missing": self.missing, "franchise": self.franchise, "bareme": bar,
            "insured_vehicle": self.side, "recommended_actions": actions or ["Aucune action : dossier coherent."],
            "disclaimer": "Une incoherence n'est pas une preuve de fraude : HIGH_RISK signifie revue humaine approfondie.",
        }


def _words(s: Any) -> list[str]:
    import re
    import unicodedata
    t = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9]+", t)
