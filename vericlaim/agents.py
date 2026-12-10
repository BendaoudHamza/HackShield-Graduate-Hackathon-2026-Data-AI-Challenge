"""Step 2 - specialists. They are the ONLY components that read raw files.
Each writes structured evidences into the EvidenceStore."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any

from .doc_classifier import ACCEPTED, MANUAL_REVIEW, REJECTED, DocumentClassifierService
from .evidence_store import Evidence, EvidenceStore
from . import cost_estimate, routing
from .ingest import Attachment
from .text_extract import ExtractionError, extract_text
from .vision import VIEW_FR, DamageAnalyzer, color_outliers

# Words a customer uses to describe a heavy impact. Compared later with the worst severity the
# vision model sees (consistency.severity_mismatch).
INTENSITY_WORDS = ("major", "majeur", "majeurs", "important", "importants", "grave", "severe", "total", "totale",
                   "lourd", "lourds", "considerable")
# FR + EN vocabulary mapped to 4 sides. "lateral"/"side"/"cote" count for both left and right:
# a customer who writes "choc lateral" without a side must not contradict a left OR right photo.
SIDE_WORDS = {
    "left": ("left", "gauche", "lateral", "side", "cote"),
    "right": ("right", "droit", "droite", "lateral", "side", "cote"),
    "front": ("front", "avant", "frontal", "face"),
    "rear": ("rear", "arriere", "back"),
}


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "x"


def declared_sides(text: str) -> list[str]:
    t = text.lower()
    return sorted({side for side, words in SIDE_WORDS.items() if any(re.search(rf"\b{w}\b", t) for w in words)})


# --------------------------------------------------------------------- form agent
def form_agent(claim: dict[str, Any], store: EvidenceStore) -> None:
    inc = claim["incident"]
    store.add(Evidence("ev-form-incident-date", "form", f"La date du sinistre declaree est le {inc['date']}.", 1.0,
                       "claim.json#/incident/date", {"incident_date": inc["date"]}, "form-field"))
    store.add(Evidence("ev-form-incident-type", "form", f"Le type d'incident declare est '{inc['type']}'.", 1.0,
                       "claim.json#/incident/type", {"incident_type": inc["type"]}, "form-field"))
    desc = inc.get("description", "")
    intensity = [w for w in INTENSITY_WORDS if re.search(rf"\b{w}\b", desc.lower())]
    store.add(Evidence("ev-form-description", "form", f"Description declaree : \"{desc}\"", 1.0,
                       "claim.json#/incident/description",
                       {"description": desc, "declared_sides": declared_sides(desc), "intensity_words": intensity},
                       "form-field+keyword-rules"))
    dom = routing.classify(desc, inc.get("type", ""))
    store.add(Evidence("ev-form-claim-domain", "form",
                       f"Domaine du sinistre (routage zero-shot) : {dom['domain']}.", float(dom["confidence"]),
                       "claim.json#/incident/description",
                       {"claim_domain": dom["domain"], "domain_scores": dom["scores"]}, dom["method"]))
    store.add(Evidence("ev-form-declared-amount", "form",
                       f"Le montant declare par l'assure est de {claim['estimated_amount_eur']} EUR.", 1.0,
                       "claim.json#/estimated_amount_eur", {"amount_eur": float(claim["estimated_amount_eur"])},
                       "form-field"))
    # Human-controlled fields: recorded only if a human entered them; never auto-filled.
    # (Kit rule: vehicle model, damaged area and quote date are entered by a person; the
    # machine may compare them with the documents but must never write them.)
    hc = claim.get("human_fields") or {}
    for key, label in (("vehicle_model", "Modele du vehicule"), ("damaged_area", "Zone endommagee"),
                       ("quotation_date", "Date du devis")):
        if hc.get(key):
            store.add(Evidence(f"ev-form-{_slug(key)}", "form", f"{label} (saisie humaine) : {hc[key]}.", 1.0,
                               f"claim.json#/human_fields/{key}", {key: hc[key], "human_controlled": True},
                               "human-entry"))


# ------------------------------------------------------------------- policy agent
def policy_agent(policy: dict[str, Any] | None, store: EvidenceStore, policy_id: str) -> None:
    if policy is None:
        store.add(Evidence("ev-policy-not-found", "contract", f"Aucune police {policy_id} trouvee.", 1.0,
                           "policies.json", {"policy_id": policy_id, "found": False}, "lookup"))
        return
    ref = f"policies.json#{policy['policy_id']}"
    store.add(Evidence("ev-policy-period", "contract",
                       f"La police {policy['policy_id']} est valide du {policy['effective_from']} au {policy['effective_to']}.",
                       1.0, ref, {"effective_from": policy["effective_from"], "effective_to": policy["effective_to"]},
                       "lookup"))
    store.add(Evidence("ev-policy-coverage", "contract",
                       f"Garanties de la police : {', '.join(policy['coverage'])}.", 1.0, ref,
                       {"coverage": list(policy["coverage"]), "product": policy.get("product")}, "lookup"))
    store.add(Evidence("ev-policy-deductible", "contract", f"Franchise contractuelle : {policy['deductible_eur']} EUR.",
                       1.0, ref, {"deductible_eur": float(policy["deductible_eur"])}, "lookup"))


# ----------------------------------------------------------------- document agent
# Regexes for the text quotes of the kit ("Montant total TTC : 4 280,00 EUR"). They are only
# used for CROSS-CHECKING: the amount read here is compared with the declared one, never
# copied into the claim.
AMOUNT_RE = re.compile(r"(?:montant\s+total(?:\s+ttc)?|total\s+ttc|total)\s*[:=]?\s*([0-9][0-9\s.,]*)\s*(eur|euros|€|mad|dh)?",
                       re.I)
DATE_RE = re.compile(r"date\s+du\s+devis\s*[:=]?\s*(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})", re.I)
ZONE_RE = re.compile(r"zone\s*[:=]\s*([^\n]+)", re.I)


def _num(s: str) -> float | None:
    # French and English number formats: "4 280,50", "4.280,50" and "4,280.50" all give 4280.5.
    # If both separators appear, the last one is the decimal separator.
    s = s.strip().replace(" ", "").replace(" ", "")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s.rstrip("."))
    except ValueError:
        return None


def _iso(d: str) -> str | None:
    try:
        if "/" in d:
            dd, mm, yy = d.split("/")
            return date(int(yy), int(mm), int(dd)).isoformat()
        return date.fromisoformat(d).isoformat()
    except ValueError:
        return None


def document_agent(atts: list[Attachment], store: EvidenceStore, clf: DocumentClassifierService,
                   cross_check: bool = True) -> list[dict[str, Any]]:
    """Classify each document; for accepted/uncertain repair quotes, read amount/date/zone
    *for cross-checking only* (they never overwrite the human-controlled claim fields)."""
    reports = []
    docs = [a for a in atts if a.kind == "document" and a.role in (None, "repair_estimate")]
    for i, att in enumerate(docs, 1):
        suffix = "" if len(docs) == 1 else f"-{i}"
        ref = att.path.name
        if att.issues:
            store.add(Evidence(f"ev-pdf-unreadable{suffix}", "pdf", f"Document {ref} inexploitable : {'; '.join(att.issues)}.",
                               1.0, ref, {"status": "extraction_failed", "issues": att.issues}, "ingest-check"))
            reports.append({"file": ref, "status": "extraction_failed", "issues": att.issues})
            continue
        try:
            ex = extract_text(att.path)
        except ExtractionError as exc:
            store.add(Evidence(f"ev-pdf-unreadable{suffix}", "pdf", f"Document {ref} illisible : {exc}.", 1.0, ref,
                               {"status": "extraction_failed", "issues": [str(exc)]}, "text-extraction"))
            reports.append({"file": ref, "status": "extraction_failed", "issues": [str(exc)]})
            continue
        verdict = clf.classify_text(ex.text, ex.method, ex.warnings)
        conf = verdict.quote_probability if verdict.quote_probability is not None else 0.5
        store.add(Evidence(
            f"ev-pdf-classification{suffix}", "pdf",
            {ACCEPTED: f"{ref} est reconnu comme devis de reparation automobile.",
             REJECTED: f"{ref} n'est pas un devis de reparation automobile.",
             MANUAL_REVIEW: f"{ref} : nature du document incertaine, verification humaine requise."}[verdict.status],
            min(max(conf, 0.0), 1.0), ref,
            {"status": verdict.status, "model_label": verdict.model_label, "model_confidence": verdict.model_confidence,
             "quote_probability": verdict.quote_probability, "auto_score": verdict.context.get("auto_score"),
             "negative_category": verdict.context.get("negative_category"), "reasons": verdict.reasons,
             "extraction_method": ex.method},
            "xlm-roberta-companydocs-v2+automotive-lexicon"))
        rep = {"file": ref, "status": verdict.status, "verdict": verdict.to_dict()}
        if cross_check and verdict.status != REJECTED:
            # Text from a digital PDF is exact; text from OCR on a scan can misread digits, so
            # evidence read by OCR gets a lower confidence (it caps the decision confidence).
            ocr_conf = 0.99 if ex.method in ("plain-text", "pymupdf") else 0.8
            m = AMOUNT_RE.search(ex.text)
            if m and _num(m.group(1)):
                amt = _num(m.group(1))
                store.add(Evidence(f"ev-pdf-estimate-amount{suffix}", "pdf",
                                   f"Le devis indique un montant total de {amt:g} {(m.group(2) or 'EUR').upper()}.",
                                   ocr_conf, f"{ref}#Montant total",
                                   {"amount_eur": amt, "use": "cross_check_only"}, f"regex/{ex.method}"))
            d = DATE_RE.search(ex.text)
            if d and _iso(d.group(1)):
                store.add(Evidence(f"ev-pdf-estimate-date{suffix}", "pdf", f"Le devis est date du {_iso(d.group(1))}.",
                                   ocr_conf, f"{ref}#Date du devis",
                                   {"estimate_date": _iso(d.group(1)), "use": "cross_check_only"}, f"regex/{ex.method}"))
            z = ZONE_RE.search(ex.text)
            if z:
                zone = z.group(1).strip()
                store.add(Evidence(f"ev-pdf-estimate-zone{suffix}", "pdf", f"Le devis concerne la zone : {zone}.",
                                   ocr_conf, f"{ref}#Zone",
                                   {"zone": zone, "zone_sides": declared_sides(zone), "use": "cross_check_only"},
                                   f"regex/{ex.method}"))
        reports.append(rep)
    return reports


# -------------------------------------------------------------------- image agent
def image_agent(atts: list[Attachment], store: EvidenceStore, analyzer: DamageAnalyzer,
                annotate_dir: Path | None = None) -> list[dict[str, Any]]:
    results = []
    seen_views: dict[str, int] = {}
    for att in [a for a in atts if a.kind == "image"]:
        if att.issues:
            vid = _slug(att.view or att.path.stem)
            store.add(Evidence(f"ev-image-{vid}-unusable", "image", f"Photo {att.path.name} inexploitable : "
                               f"{'; '.join(att.issues)}.", 1.0, att.path.name,
                               {"view": att.view, "usable": False, "issues": att.issues}, "ingest-check"))
            continue
        r = analyzer.analyze(att.path, att.view, annotate_dir)
        results.append(r)
        n = seen_views.get(r.view, 0)
        seen_views[r.view] = n + 1
        vid = _slug(r.view) + (f"-{n + 1}" if n else "")
        ref = att.path.name
        if r.error or not r.quality.get("usable", True):
            issues = r.quality.get("issues", []) + ([r.error] if r.error else [])
            store.add(Evidence(f"ev-image-{vid}-low-quality", "image",
                               f"Photo {VIEW_FR.get(r.view, r.view)} de qualite insuffisante : {'; '.join(issues)}.",
                               0.95, ref, {"view": r.view, "usable": False, "quality": r.quality, "issues": issues},
                               r.method))
            if r.error:
                continue
        if r.view_mismatch:
            vm = r.view_mismatch
            store.add(Evidence(f"ev-image-{vid}-view-mismatch", "image",
                               f"La photo deposee comme vue {VIEW_FR.get(r.view, r.view)} montre surtout le "
                               f"cote oppose ({VIEW_FR.get(vm['looks_like'], vm['looks_like'])}) : mauvaise vue ou autre vehicule.", 0.7, ref,
                               {"view": r.view, **vm}, "parts-family-areas"))
        if r.detections:
            # At most 6 detections per view: beyond that it is usually the same dent detected
            # several times, and it would only make the report harder to read.
            for k, d in enumerate(r.detections[:6], 1):
                store.add(Evidence(
                    f"ev-image-{vid}-damage-{k}", "image",
                    f"Vue {VIEW_FR.get(r.view, r.view)} : {d['damage_label']} detecte(e) sur {d['location']} "
                    f"(gravite {d['severity']}).", float(d["confidence"]),
                    f"{ref}#{_slug(d['location'])}",
                    {"view": r.view, "zone": d["location"], "part": d.get("part"), "damage_class": d["damage_class"],
                     "severity": d["severity"], "coverage": d.get("coverage"), "bbox": d.get("bbox"),
                     "location_method": d.get("location_method")}, r.method))
        else:
            store.add(Evidence(f"ev-image-{vid}-no-damage", "image",
                               f"La vue {VIEW_FR.get(r.view, r.view)} ne montre pas de dommage detectable.",
                               # "no damage" is weaker evidence from a real photo (the model may
                               # just have missed it) than from the kit's synthetic SVG drawings.
                               0.8 if "svg" in r.method else 0.6, ref,
                               {"view": r.view, "severity": "none", "parts_seen": r.parts_seen}, r.method))
    est = cost_estimate.estimate([r.to_dict() for r in results if not r.error])
    if est:
        dmg_ids = [e.evidence_id for e in store.by_type("image") if "-damage-" in e.evidence_id]
        store.add(Evidence("ev-image-cost-estimate", "image",
                           f"Estimation indicative du cout de reparation d'apres les photos : {est['low_eur']:g} - "
                           f"{est['high_eur']:g} EUR ({len(est['lines'])} piece(s)).", 0.5, "multi-view",
                           {"estimate_low_eur": est["low_eur"], "estimate_high_eur": est["high_eur"],
                            "lines": est["lines"], "from_evidence": dmg_ids[:6], "informational": True},
                           est["method"]))
    # Same car on every photo? We compare the median body colour (Lab space) between views; a
    # view far from the others suggests a photo of another vehicle.
    outl = color_outliers(results)
    if outl:
        store.add(Evidence("ev-image-vehicle-mismatch", "image",
                           "La couleur de carrosserie differe fortement entre les vues : "
                           + ", ".join(f"{o['view']} (dE~{o['delta_e']})" for o in outl)
                           + ". Les photos pourraient ne pas montrer le meme vehicule.",
                           0.6, "multi-view", {"outliers": outl}, "lab-color-median"))
    return [r.to_dict() for r in results]


def missing_evidence(missing: list[str], store: EvidenceStore) -> None:
    labels = {"damage_photo": "Aucune photo du dommage n'a ete fournie.",
              "repair_estimate": "Aucun devis de reparation n'a ete fourni."}
    for m in missing:
        store.add(Evidence(f"ev-ingest-missing-{_slug(m)}", "form", labels.get(m, f"Piece manquante : {m}."), 1.0,
                           "claim.json#/attachments", {"missing": m}, "ingest-check"))


# ------------------------------------------------------------ verification agent (cross-document)
# Cross-document rules whose failure is a factual contradiction (dates, amounts, identity,
# damage location). Other rule failures are quality issues: they send the case to a human but
# do not count in the fraud score.
FRAUD_RELEVANT = {"DAT-03", "DAT-05", "DAT-07", "DEV-04", "DEV-05", "DEV-06", "IDN-01", "IDN-02", "IDN-03", "IDN-04",
                  "VIS-02", "VIS-03", "CON-06", "FIN-02", "FIN-03", "FIN-04"}
_SRC_TYPE = {"constat": "pdf", "devis": "pdf", "dates": "pdf", "identity": "pdf", "visual": "image",
             "contract": "contract", "financial": "pdf", "documents": "form"}


def verification_agent(claim: dict, atts: list[Attachment], policy: dict | None, image_results: list[dict],
                       store: EvidenceStore, extractors, progress=None) -> dict:
    """Extract constat / devis / contract / registration / identity with the local document AI,
    run the cross-document engine, and expose the findings to the EvidenceStore (so the blind
    arbiter can route on them and cite them)."""
    from .verification import ClaimBundle, Engine

    def say(msg):
        if progress:
            progress(msg)

    ex = {}
    for att in atts:
        if att.kind != "document" or att.issues or att.role not in ("constat", "repair_estimate", "contract",
                                                                    "registration", "identity"):
            continue
        key = {"repair_estimate": "devis"}.get(att.role, att.role)
        if key in ex:
            continue
        say(f"Lecture du document : {key} ({att.path.name})")
        if key == "constat":
            ex[key] = extractors.constat(att.path)
        elif key == "devis":
            ex[key] = extractors.devis(att.path)
        else:
            ex[key] = extractors.generic(key, att.path)
    inc, hf = claim["incident"], claim.get("human_fields") or {}
    decl = {"incident_date": inc.get("date"), "incident_type": inc.get("type"), "description": inc.get("description"),
            "claimed_amount": claim.get("estimated_amount_eur"), "currency": claim.get("currency", "EUR"),
            "requested_reimbursement": hf.get("requested_reimbursement"),
            "vehicle_model": hf.get("vehicle_model"), "vehicle_plate": hf.get("vehicle_plate"),
            "damaged_area": hf.get("damaged_area"), "quotation_date": hf.get("quotation_date"),
            "insured_vehicle": hf.get("insured_vehicle"), "third_party": bool(claim.get("third_party"))}
    # A second, independent model confirms an uncertain estimate classification
    dv = ex.get("devis")
    if dv is not None and dv.backend == "nuextract3" and dv.detected_type == "devis":
        from .parts import parse_part
        n_parts = sum(1 for li in dv.line_items if parse_part(li.get("designation") or ""))
        for e in store.by_type("pdf"):
            if e.evidence_id.startswith("ev-pdf-classification") and e.attributes.get("status") == "manual_review" \
                    and e.source_ref == dv.file and n_parts >= 2:
                e.attributes["status"] = "accepted"
                e.attributes["reasons"] = list(e.attributes.get("reasons", [])) + [
                    f"Confirme par NuExtract3 : type 'devis de reparation automobile', {n_parts} pieces automobiles reconnues."]
                e.claim = f"{dv.file} est reconnu comme devis de reparation automobile (NuExtract3 + lexique des pieces)."
    say("Verification croisee des documents")
    bundle = ClaimBundle(claim["claim_id"], decl, ex.get("constat"), ex.get("devis"), ex.get("contract"),
                         ex.get("registration"), ex.get("identity"), policy, image_results)
    report = Engine().run(bundle)
    report["extractions"] = {k: v.to_dict() for k, v in ex.items()}
    for f in report["findings"]:
        if f["severity"] == "info":
            continue
        eid = f"ev-verif-{f['rule'].lower()}-{f['id'].lower()}"
        refs = "; ".join(f"{e.get('document')}#{e.get('field')}" + (f" p.{e['page']}" if e.get("page") else "")
                         for e in f["evidence"][:4])
        conf = min([e["confidence"] for e in f["evidence"] if isinstance(e.get("confidence"), (int, float))] or [0.9])
        store.add(Evidence(eid, _SRC_TYPE.get(f["category"], "form"), f"{f['title']} : {' '.join(f['explanation'])}",
                           max(min(conf, 1.0), 0.05), refs[:300] or "verification",
                           {"rule": f["rule"], "severity": f["severity"], "category": f["category"],
                            "action": f["action"]}, "cross-document-engine"))
        f["evidence_id"] = eid
    return report


def verification_findings(report: dict) -> list[dict]:
    """Map engine findings to the arbiter's finding kinds (no 'fraud' wording)."""
    out = []
    for f in report.get("findings", []):
        if f["severity"] not in ("critical", "major") or "evidence_id" not in f:
            continue
        if f["rule"] in ("DOC-01", "DOC-02"):
            kind = "missing"
        elif f["rule"] in FRAUD_RELEVANT:
            kind = "contradiction"
        elif f["rule"] == "CTR-01":
            continue  # already handled by the policy check (C-02)
        else:
            kind = "quality"
        sev = "high" if f["severity"] == "critical" else "medium"
        out.append({"kind": kind, "code": f"verif_{f['rule'].lower().replace('-', '_')}", "severity": sev,
                    "message": f["title"], "evidence_ids": [f["evidence_id"]]})
    return out
