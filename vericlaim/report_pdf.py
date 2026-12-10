"""PDF "dossier de decision" generated at the end of every case (ReportLab, pure Python, offline).

Built ONLY from the pipeline result (decision, EvidenceStore, verification report, specialist
outputs): every statement in the PDF is the one the UI shows, with its evidence_id, so the PDF
is an auditable export of the traceable decision, not a new interpretation.

  build(result, out_path)            -> Path     (result = Pipeline.run(...) dict or the web _public dict)
"""
from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

DECISION_FR = {"covered": "COUVERT", "not_covered": "NON COUVERT", "undetermined": "NON DETERMINE"}
ROUTE_FR = {"automatic": "decision automatique", "human_review": "revue humaine", "fraud_review": "revue fraude"}
STATUS_FR = {"VERIFIED": "VERIFIE", "NEEDS_REVIEW": "A REVOIR", "HIGH_RISK": "RISQUE ELEVE", "INCOMPLETE": "INCOMPLET"}
SEV_FR = {"critical": "CRITIQUE", "major": "MAJEUR", "minor": "mineur", "info": "info"}
SEV_COLOR = {"critical": "#b3261e", "major": "#c26a00", "minor": "#8a7a00", "info": "#5b6470"}


def _t(v: Any, n: int | None = None) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str) if v is not None else "-"
    if n and len(s) > n:
        s = s[: n - 1] + "..."
    return escape(s)


def _get(res: dict, *path, default=None):
    cur: Any = res
    for p in path:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(p)
    return default if cur is None else cur


def build(result: dict[str, Any], out_path: str | Path, annotated: dict[str, str] | None = None) -> Path:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                    TableStyle)

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    ss = getSampleStyleSheet()
    H1 = ParagraphStyle("h1", parent=ss["Heading1"], fontSize=17, spaceAfter=2, textColor=colors.HexColor("#0f2a4a"))
    H2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=12.5, spaceBefore=9, spaceAfter=4,
                        textColor=colors.HexColor("#0f2a4a"))
    B = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9, leading=12, alignment=TA_LEFT)
    S = ParagraphStyle("s", parent=B, fontSize=7.6, leading=9.6, textColor=colors.HexColor("#444444"))
    M = ParagraphStyle("m", parent=S, fontName="Courier", fontSize=7.2, leading=9)

    d = result.get("decision") or {}
    v = result.get("verification") or {}
    store = result.get("evidence_store") or {}
    evs = {e["evidence_id"]: e for e in store.get("evidences", [])}
    fr = result.get("fraud_detail") or d.get("fraud_detail") or {}
    cid = result.get("claim_id") or d.get("claim_id") or "?"
    now = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")

    def table(rows, widths, head=True, zebra=True, style_extra=None):
        t = Table(rows, colWidths=widths, repeatRows=1 if head else 0)
        st = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("FONTSIZE", (0, 0), (-1, -1), 8),
              ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#c9d1db")),
              ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
        if head:
            st += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f2a4a")),
                   ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)]
        if zebra:
            for i in range(1 if head else 0, len(rows)):
                if i % 2 == 0:
                    st.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f3f6f9")))
        t.setStyle(TableStyle(st + (style_extra or [])))
        return t

    P = lambda x, st=B: Paragraph(x, st)  # noqa: E731
    flow: list = []

    # ---------------------------------------------------------------- header
    flow += [P("VeriClaim - dossier de decision", H1),
             P(f"Dossier <b>{_t(cid)}</b> &nbsp;|&nbsp; genere le {now} &nbsp;|&nbsp; statut technique "
               f"<b>{_t(d.get('status') or result.get('status'))}</b>", S), Spacer(1, 6)]

    dec = DECISION_FR.get(d.get("decision"), d.get("decision") or "-")
    route = ROUTE_FR.get(d.get("route"), d.get("route") or "-")
    col = "#1e7f4f" if d.get("decision") == "covered" else ("#b3261e" if d.get("route") == "fraud_review"
                                                            or d.get("decision") == "not_covered" else "#c26a00")
    fs = d.get("fraud_score")
    B2 = ParagraphStyle("b2", parent=B, leading=17)
    summary = [
        [P(f"<font size=13 color='{col}'><b>{_t(dec)}</b></font><br/>route : <b>{_t(route)}</b>", B2),
         P(f"<b>Rapport de verification</b><br/><font size=14><b>{_t(v.get('score'))}</b></font> / 100 "
           f"&nbsp;<b>{_t(STATUS_FR.get(v.get('status'), v.get('status')))}</b>", B2),
         P(f"<b>Risque de fraude</b><br/><font size=14><b>{'-' if fs is None else f'{fs:.2f}'}</b></font> "
           f"({_t(d.get('fraud_risk'))}) seuil {_t(fr.get('threshold', 0.5))}", B2),
         P(f"<b>Montant eligible</b><br/><font size=13><b>{_t(d.get('eligible_amount_eur'))}</b></font> EUR<br/>"
           f"confiance {_t(d.get('confidence'))} - revue humaine : <b>{'oui' if d.get('needs_human_review') else 'non'}</b>", B2)],
    ]
    flow.append(table(summary, [45 * mm, 45 * mm, 45 * mm, 47 * mm], head=False, zebra=False,
                      style_extra=[("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f3f6f9"))]))
    flow += [Spacer(1, 4), P(f"<b>Explication :</b> {_t(d.get('explanation'))}"),
             P("Un score de fraude eleve n'est pas une preuve de fraude : il declenche une revue humaine (clause C-04). "
               "Document genere automatiquement a partir de l'EvidenceStore ; donnees synthetiques.", S)]

    # ---------------------------------------------------------------- citations
    flow.append(P("1. Preuves et clauses citees par l'arbitre", H2))
    rows = [["citation", "source", "affirmation (texte de la preuve)", "conf."]]
    for c in d.get("citations") or []:
        e = evs.get(c) or evs.get("ev-clause-" + c.lower()) if c.startswith("C-") else evs.get(c)
        if e is None and c.startswith("C-"):
            e = next((x for x in evs.values() if (x.get("attributes") or {}).get("clause_id") == c), None)
        rows.append([P(f"<b>{_t(c)}</b>", S), P(_t(e.get("source_type") if e else "-"), S),
                     P(_t(e.get("claim"), 260) if e else "<font color='#b3261e'>absente de l'EvidenceStore</font>", S),
                     P(_t(e.get("confidence")) if e else "-", S)])
    cc = result.get("citation_check") or {}
    flow.append(table(rows, [36 * mm, 16 * mm, 118 * mm, 12 * mm]))
    if cc:
        flow.append(P(f"Controle automatique : {_t(cc.get('citations_existing'))}/{_t(cc.get('citations_total'))} "
                      f"citations existent dans l'EvidenceStore ; validite : <b>{_t(cc.get('valid'))}</b>.", S))
    rg = d.get("regeneration") or {}
    if rg.get("attempted"):
        flow.append(P(f"Premiere sortie de l'arbitre <b>rejetee</b> ({_t('; '.join(rg.get('first_errors') or []), 300)}) ; "
                      f"regeneration : <b>{'reussie' if rg.get('succeeded') else 'echec -> revue humaine'}</b>"
                      + (f", citations retirees : {_t(', '.join(rg.get('dropped_citations') or []))}" if rg.get("succeeded") else "")
                      + ".", S))
    dom = evs.get("ev-form-claim-domain")
    if dom:
        a_ = dom.get("attributes") or {}
        flow.append(P(f"Routage du domaine ({_t((dom.get('attributes') or {}).get('method'))}) : "
                      f"<b>{_t(a_.get('claim_domain'))}</b> - scores {_t(a_.get('domain_scores'), 160)}.", S))

    # ---------------------------------------------------------------- fraud
    flow.append(P("2. Score de fraude explicable", H2))
    sig = fr.get("signals") or []
    if sig:
        rows = [["signal", "poids", "message", "preuves"]]
        for s_ in sig:
            rows.append([P(_t(s_.get("code")), S), P(_t(s_.get("weight")), S), P(_t(s_.get("message"), 220), S),
                         P(_t(", ".join(s_.get("evidence_ids") or []), 120), M)])
        flow.append(table(rows, [36 * mm, 12 * mm, 84 * mm, 50 * mm]))
    else:
        flow.append(P("Aucun signal de contradiction (une piece manquante n'est pas un signal de fraude, clause C-03).", B))
    ml = fr.get("ml") or {}
    if ml.get("probability") is not None:
        flow.append(P(f"Second avis appris : <b>{_t(ml.get('model'))}</b> - P(fraude) = <b>{_t(ml.get('probability'))}</b> "
                      f"(table de {_t(ml.get('n_train'))} dossiers SYNTHETIQUES). Il ne peut qu'ajouter un signal cite.", S))

    # ---------------------------------------------------------------- verification
    if v and not v.get("error"):
        flow.append(P("3. Verification croisee des documents", H2))
        fnd = [f for f in v.get("findings") or [] if f.get("severity") != "info"]
        if fnd:
            rows = [["gravite", "regle", "constat", "action"]]
            for f in fnd:
                rows.append([P(f"<font color='{SEV_COLOR.get(f['severity'], '#000')}'><b>{SEV_FR.get(f['severity'])}</b></font>", S),
                             P(_t(f.get("rule")), S),
                             P(f"<b>{_t(f.get('title'))}</b><br/>{_t(' '.join(f.get('explanation') or []), 300)}", S),
                             P(_t(f.get("action"), 140), S)])
            flow.append(table(rows, [17 * mm, 14 * mm, 106 * mm, 45 * mm]))
        else:
            flow.append(P("Aucune incoherence detectee entre les documents.", B))
        frc = v.get("franchise") or {}
        if frc:
            flow.append(P(f"<b>Franchise :</b> {_t(frc.get('explanation'))}", S))
        bar = v.get("bareme") or {}
        if bar:
            txt = (f"Cas CID {bar.get('cid_case')} : {bar.get('cid_title')} - A {bar.get('share_A')} % / B {bar.get('share_B')} %"
                   if bar.get("cid_case") else str(bar.get("status")))
            flow.append(P(f"<b>Bareme de responsabilite (CID Maroc, a confirmer) :</b> {_t(txt)}", S))
        acts = v.get("recommended_actions") or []
        if acts:
            flow.append(P("<b>Actions recommandees :</b> " + " ; ".join(f"{i}. {_t(a)}" for i, a in enumerate(acts, 1)), S))

        # extracted fields
        for kind, x in (v.get("extractions") or {}).items():
            fields = [(k, f) for k, f in (x.get("fields") or {}).items() if not k.startswith("_") and f.get("value") not in (None, "", [])]
            if not fields and not x.get("line_items"):
                continue
            block = [P(f"<b>Donnees extraites - {_t(kind)}</b> ({_t(x.get('file'))}, methode {_t(x.get('backend'))}, "
                       f"type detecte {_t(x.get('detected_type'))})", S)]
            rows = [["champ", "valeur", "conf."]] + [[P(_t(k), S), P(_t(f.get("value"), 160), S), P(_t(f.get("confidence")), S)]
                                                     for k, f in fields[:40]]
            block.append(table(rows, [45 * mm, 120 * mm, 17 * mm]))
            if x.get("line_items"):
                rows = [["#", "designation", "qte", "PU", "montant"]] + [
                    [str(li.get("n")), P(_t(li.get("designation"), 80), S), _t(li.get("quantite")), _t(li.get("prix_unitaire")),
                     _t(li.get("montant"))] for li in x["line_items"][:30]]
                block.append(table(rows, [8 * mm, 100 * mm, 18 * mm, 26 * mm, 30 * mm]))
            flow += [Spacer(1, 4), KeepTogether(block)]

    # ---------------------------------------------------------------- photos
    imgs = result.get("images") or _get(result, "stages", "specialists", "images", default=[]) or []
    if imgs:
        flow.append(P("4. Analyse des photos", H2))
        for im in imgs:
            lines = [f"<b>Vue {_t(im.get('view'))}</b> ({_t(im.get('file'))}) - gravite <b>{_t(im.get('severity'))}</b> - "
                     f"surface endommagee {_t(im.get('damaged_area_pct'))} % - methode {_t(im.get('method'))}"]
            for det in (im.get("detections") or [])[:8]:
                lines.append(f"&bull; {_t(det.get('damage_label'))} sur <b>{_t(det.get('location'))}</b> "
                             f"({_t(det.get('severity'))}, conf {_t(det.get('confidence'))}, {_t(det.get('evidence_level'))})")
            for rj in (im.get("rejected_detections") or [])[:5]:
                lines.append(f"<font color='#5b6470'>ecarte : {_t(rj.get('damage_class'))} - {_t(rj.get('reason'))}</font>")
            q = im.get("quality") or {}
            if q.get("usable") is False:
                lines.append(f"<font color='#b3261e'>Qualite : {_t('; '.join(q.get('issues') or []))}</font>")
            path = (annotated or {}).get(im.get("view")) or im.get("annotated_path")
            cell = P("<br/>".join(lines), S)
            if path and Path(path).exists():
                try:
                    from reportlab.lib.utils import ImageReader
                    iw, ih = ImageReader(path).getSize()
                    w = 62 * mm
                    flow.append(table([[Image(path, width=w, height=w * ih / iw), cell]], [66 * mm, 116 * mm],
                                      head=False, zebra=False))
                    continue
                except Exception:  # noqa: BLE001
                    pass
            flow.append(cell)
    for e in [x for x in evs.values() if x["evidence_id"].startswith("ev-image-reused-")]:
        flow.append(P(f"<font color='#b3261e'><b>Photo deja utilisee :</b></font> {_t(e.get('claim'), 300)} "
                      f"<font face='Courier' size=7>[{_t(e['evidence_id'])}]</font>", B))
    ce = evs.get("ev-image-cost-estimate")
    if ce:
        a_ = ce.get("attributes") or {}
        flow.append(P(f"<b>Estimation indicative du cout d'apres les photos</b> (grille synthetique piece x gravite, "
                      f"information seulement) : <b>{_t(a_.get('estimate_low_eur'))} - {_t(a_.get('estimate_high_eur'))} EUR</b>"
                      + (f" - {_t(result.get('cost_comparison'))}" if result.get("cost_comparison") else ""), B))
        rows = [["piece", "dommage", "gravite", "action", "base EUR"]] + [
            [P(_t(l_.get("part")), S), _t(l_.get("damage")), _t(l_.get("severity")), P(_t(l_.get("action")), S),
             _t(l_.get("base_eur"))] for l_ in (a_.get("lines") or [])]
        flow.append(table(rows, [50 * mm, 30 * mm, 22 * mm, 58 * mm, 22 * mm]))

    # ---------------------------------------------------------------- audio / routing
    au = [e for e in evs.values() if e.get("source_type") == "audio"]
    if au:
        flow.append(P("5. Declaration audio", H2))
        for e in au:
            flow.append(P(f"<b>{_t(e['evidence_id'])}</b> : {_t(e.get('claim'), 400)}", S))

    # ---------------------------------------------------------------- evidence store
    flow += [PageBreak(), P("Annexe A - EvidenceStore (seule entree de l'arbitre aveugle)", H2)]
    rows = [["evidence_id", "source", "affirmation", "conf."]]
    for e in store.get("evidences", []):
        rows.append([P(_t(e.get("evidence_id")), M), P(_t(e.get("source_type")), S), P(_t(e.get("claim"), 230), S),
                     P(_t(e.get("confidence")), S)])
    flow.append(table(rows, [52 * mm, 14 * mm, 104 * mm, 12 * mm]))
    cons = store.get("consistency") or {}
    if cons:
        flow.append(P(f"Coherence : <b>{_t(cons.get('status'))}</b> - " + _t(" | ".join(cons.get("issues") or []), 900), S))

    # ---------------------------------------------------------------- letter + timings
    if result.get("letter"):
        flow.append(P("Annexe B - Projet de lettre (a relire avant envoi)", H2))
        for para in str(result["letter"]).split("\n"):
            flow.append(P(_t(para) or "&nbsp;", B))
    tm = result.get("timings_ms") or {}
    if tm:
        flow.append(P("Annexe C - Latence par etape (ms)", H2))
        flow.append(P(" &nbsp; ".join(f"{_t(k)} : <b>{_t(x)}</b>" for k, x in tm.items()), S))

    def deco(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#5b6470"))
        canvas.drawString(15 * mm, 9 * mm, f"VeriClaim - {cid} - prototype, donnees synthetiques - pas une decision d'assurance reelle")
        canvas.drawRightString(195 * mm, 9 * mm, f"page {doc.page}")
        canvas.restoreState()

    SimpleDocTemplate(str(out), pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=13 * mm,
                      bottomMargin=15 * mm, title=f"VeriClaim {cid}", author="VeriClaim").build(
        flow, onFirstPage=deco, onLaterPages=deco)
    return out


def build_eval(metrics: dict[str, Any], out_path: str | Path) -> Path:
    """Evaluation report (results/eval/REPORT.pdf) from eval/run_eval.py metrics.json."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    ss = getSampleStyleSheet()
    H1 = ParagraphStyle("h1", parent=ss["Heading1"], fontSize=17, textColor=colors.HexColor("#0f2a4a"))
    H2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=12, spaceBefore=8, textColor=colors.HexColor("#0f2a4a"))
    S = ParagraphStyle("s", parent=ss["BodyText"], fontSize=7.8, leading=9.8)
    P = lambda x, st=S: Paragraph(x, st)  # noqa: E731

    def table(rows, widths):
        t = Table([[P(_t(c, 300)) if not isinstance(c, Paragraph) else c for c in r] for r in rows],
                  colWidths=widths, repeatRows=1)
        st = [("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#c9d1db")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
              ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dfe7f0"))]
        t.setStyle(TableStyle(st))
        return t

    flow = [P("VeriClaim - rapport d'evaluation", H1),
            P(f"Genere le {_t(metrics.get('generated_at'))} par <font face='Courier'>python eval/run_eval.py</font>. "
              "Donnees 100 % synthetiques ; les chiffres ci-dessous sont recalcules a chaque execution.")]
    for sec, obj in (metrics.get("summary") or {}).items():
        flow.append(P(_t(sec), H2))
        flow.append(table([["mesure", "valeur"]] + [[k, v] for k, v in obj.items()], [70 * mm, 112 * mm]))
    flow.append(P("Cas (dev + holdout)", H2))
    rows = [["split", "cas", "attendu", "obtenu", "fraude", "citations"]]
    for c in metrics.get("cases") or []:
        ok = "OK" if c["route_ok"] and c["decision_ok"] else "ERREUR"
        rows.append([c["split"], c["claim_id"], f"{c['expected_route']} / {c['expected_decision']}",
                     f"{c['route']} / {c['decision']} {ok}", c["fraud_score"], ", ".join(c["citations"])])
    flow.append(table(rows, [16 * mm, 24 * mm, 38 * mm, 42 * mm, 14 * mm, 48 * mm]))
    if metrics.get("perturbations"):
        flow.append(P("Perturbations", H2))
        rows = [["perturbation", "attendu", "obtenu", "explication"]]
        rows += [[p["description"], p["expected_route"], f"{p['route']} / {p['decision']}", p["explanation"][:200]]
                 for p in metrics["perturbations"]]
        flow.append(table(rows, [42 * mm, 24 * mm, 34 * mm, 82 * mm]))
    if metrics.get("tamper_tests"):
        flow.append(P("Falsification de sorties : rejet puis regeneration", H2))
        rows = [["falsification", "rejetee", "regeneree", "apres", "erreurs"]]
        rows += [[t["tamper"], t["rejected"], t.get("regenerated"), t.get("after_regeneration"), "; ".join(t["errors"])]
                 for t in metrics["tamper_tests"]]
        flow.append(table(rows, [30 * mm, 15 * mm, 17 * mm, 34 * mm, 86 * mm]))
    flow += [Spacer(1, 6), P("Limites : labels du holdout ecrits par l'equipe ; vision sans verite terrain de dommages "
                             "sur photos reelles ; poids du score de fraude fixes a la main ; un score n'est pas une preuve.")]
    SimpleDocTemplate(str(out), pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=13 * mm,
                      bottomMargin=14 * mm, title="VeriClaim evaluation").build(flow)
    return out
