"""Approved customer wording. Only typed decision fields may enter these templates."""

from decimal import Decimal
from typing import Literal

Language = Literal["en", "fr", "ar"]
COPY = {
    "greeting": ("Dear policyholder,", "Madame, Monsieur,", "حضرة المؤمن له،"),
    "covered": (
        "Your claim has been approved.",
        "Votre demande a été acceptée.",
        "تمت الموافقة على طلب التعويض.",
    ),
    "not_covered": (
        "Your claim has been declined under the applicable policy terms.",
        "Votre demande a été refusée au titre des conditions applicables du contrat.",
        "رُفض طلب التعويض بموجب شروط الوثيقة المنطبقة.",
    ),
    "missing": (
        "We need further supporting documents to assess your claim.",
        "Des justificatifs complémentaires sont nécessaires pour examiner votre demande.",
        "نحتاج إلى مستندات إضافية لدراسة طلبكم.",
    ),
    "investigation": (
        "Your claim is undergoing additional review.",
        "Votre demande fait l’objet d’un examen complémentaire.",
        "يخضع طلبكم لمراجعة إضافية.",
    ),
    "covered_next": (
        "Please contact your claims handler to confirm payment arrangements.",
        "Veuillez contacter votre gestionnaire pour confirmer les modalités de paiement.",
        "يرجى التواصل مع مسؤول الملف لتأكيد ترتيبات الدفع.",
    ),
    "not_covered_next": (
        "You may request a review and submit supporting information to your claims handler.",
        "Vous pouvez demander un réexamen et transmettre des justificatifs à votre gestionnaire.",
        "يمكنكم طلب إعادة النظر وتقديم مستندات داعمة إلى مسؤول الملف.",
    ),
    "missing_next": (
        "Please send the requested records with your claim reference.",
        "Merci de transmettre les justificatifs demandés avec la référence de votre dossier.",
        "يرجى إرسال المستندات المطلوبة مع رقم الملف.",
    ),
    "investigation_next": (
        "Your claims handler will contact you if further information is required.",
        "Votre gestionnaire vous contactera si des renseignements complémentaires sont nécessaires.",
        "سيتواصل معكم مسؤول الملف إذا لزم تقديم معلومات إضافية.",
    ),
    "clauses": ("Applicable clauses", "Clauses applicables", "البنود المنطبقة"),
    "repair": (
        "Verified repair estimate",
        "Devis de réparation vérifié",
        "تقدير الإصلاح المعتمد",
    ),
    "deductible": ("Deductible", "Franchise", "مبلغ التحمل"),
    "eligible": (
        "Eligible compensation",
        "Indemnisation admissible",
        "التعويض المستحق",
    ),
    "limit": ("Contractual limit", "Plafond contractuel", "الحد التعاقدي"),
    "sign": ("Claims team", "Service des sinistres", "فريق التعويضات"),
    "documents": ("Requested records", "Pièces demandées", "المستندات المطلوبة"),
    "policy_id": ("Policy number", "Numéro de police", "رقم الوثيقة"),
    "policy_clause": ("Policy wording", "Conditions du contrat", "نص الوثيقة"),
    "applicable_policy": (
        "Policy schedule",
        "Conditions particulières",
        "جدول الوثيقة",
    ),
    "vehicle_damage": (
        "Damage inspection or photographs",
        "Constat des dommages ou photographies",
        "تقرير الأضرار أو صورها",
    ),
    "repair_amount_eur": (
        "Itemized repair estimate",
        "Devis de réparation détaillé",
        "تقدير إصلاح مفصل",
    ),
    "incident_date": (
        "Dated incident record",
        "Justificatif daté du sinistre",
        "إثبات تاريخ الحادث",
    ),
    "incident_type": ("Incident report", "Constat du sinistre", "تقرير الحادث"),
    "incident_description": (
        "Description of the incident",
        "Description du sinistre",
        "وصف الحادث",
    ),
    "other_record": ("Supporting record", "Justificatif", "مستند داعم"),
    "unknown": ("Undetermined", "Indéterminé", "غير محدد"),
    "risk": (
        "Investigation score (0–1)",
        "Indice de risque (0–1)",
        "مؤشر المخاطر (0–1)",
    ),
    "signals": (
        "Indicators for investigation",
        "Indicateurs à vérifier",
        "مؤشرات تستلزم التحقق",
    ),
    "history": (
        "Current observations linked to earlier claims",
        "Observations liées à des dossiers antérieurs",
        "مشاهدات مرتبطة بمطالبات سابقة",
    ),
    "resolve": (
        "Seek independent verification of the cited observations.",
        "Vérifiez les observations citées à l’aide de sources indépendantes.",
        "تحققوا من المشاهدات المذكورة اعتماداً على مصادر مستقلة.",
    ),
    "no_support": (
        "The validated claim record does not support an answer.",
        "Le dossier vérifié ne permet pas de répondre.",
        "لا تدعم بيانات الملف المعتمدة إجابة عن هذا السؤال.",
    ),
    "evidence": ("Supporting observations", "Observations à l’appui", "الأدلة الداعمة"),
    "ask_evidence": (
        "Which evidence supports this?",
        "Quelles preuves étayent cette décision ?",
        "ما الأدلة الداعمة لهذا القرار؟",
    ),
    "ask_clauses": (
        "Which clauses apply?",
        "Quelles clauses s’appliquent ?",
        "ما البنود المنطبقة؟",
    ),
    "ask_missing": (
        "Which documents are missing?",
        "Quels justificatifs manquent ?",
        "ما المستندات الناقصة؟",
    ),
    "none": ("None recorded", "Aucun élément enregistré", "لا توجد عناصر مسجلة"),
}


def tr(key, lang):
    return COPY[key][("en", "fr", "ar").index(lang)]


def category(row, decision):
    if row.action == "approve":
        return "covered"
    if row.action == "decline":
        return "not_covered"
    if row.action == "request_evidence":
        return "missing"
    if row.action == "escalate":
        return "investigation"
    if decision.decision != "undetermined":
        return decision.decision
    return (
        "missing"
        if decision.missing_documents and decision.route != "fraud_review"
        else "investigation"
    )


def records(row, decision, lang):
    fields = row.detail.get("requested_fields") or decision.missing_documents
    return ", ".join(
        dict.fromkeys(tr(f if f in COPY else "other_record", lang) for f in fields)
    )


def amounts(store, lang):
    calc = store.coverage_finding.calculation
    return "\n".join(
        f"{tr(label, lang)} — EUR {Decimal(calc[field]):.2f}"
        for label, field in (
            ("repair", "repair_amount_eur"),
            ("deductible", "deductible_eur"),
            ("limit", "limit_eur"),
            ("eligible", "eligible_amount_eur"),
        )
        if calc.get(field) is not None
    )


def letter(row, store, decision, lang):
    kind = category(row, decision)
    lines = [tr("greeting", lang), row.claim_id, tr(kind, lang)]
    if (
        kind == "not_covered"
        and store.coverage_finding.decision == "not_covered"
        and coverage_reason(store, lang)
    ):
        lines.append(coverage_reason(store, lang))
    refs = row.detail.get("citations", decision.citations)
    store.resolve(refs)
    # Only publicly reviewed coverage, exclusions, evidence and deductible clauses.
    clauses = [
        e.attributes["value"]["clause_id"]
        for e in store.resolve(refs)
        if e.source_type == "contract"
        and e.attributes.get("field") == "policy_clause"
        and e.attributes["value"]["clause_id"] in {"C-01", "C-02", "C-03", "C-05"}
    ]
    if clauses and kind != "investigation":
        lines.append(tr("clauses", lang) + " — " + ", ".join(clauses))
    if kind == "covered":
        if store.coverage_finding.calculation.get("eligible_amount_eur") is None:
            raise ValueError("missing_verified_financials")
        calc = store.coverage_finding.calculation
        net = max(Decimal(0), calc["repair_amount_eur"] - calc["deductible_eur"])
        if calc.get("limit_eur") is not None:
            net = min(net, calc["limit_eur"])
        if net != calc["eligible_amount_eur"] or (
            decision.decision == "covered"
            and net != Decimal(str(decision.financials.eligible_amount_eur))
        ):
            raise ValueError("letter_financial_mismatch")
        lines.append(amounts(store, lang))
    if kind == "missing" and records(row, decision, lang):
        lines.append(tr("documents", lang) + " — " + records(row, decision, lang))
    lines.extend([tr(kind + "_next", lang), tr("sign", lang)])
    return {
        "claim_id": row.claim_id,
        "version": row.version,
        "language": lang,
        "category": kind,
        "body": "\n\n".join(lines),
    }


REASONS = {
    "Mechanical failure without an insured collision.": (
        "La panne mécanique est survenue sans collision assurée.",
        "حدث العطل الميكانيكي دون تصادم مشمول بالتغطية.",
    ),
    "Incident outside the policy effective dates.": (
        "Le sinistre est survenu hors période de garantie.",
        "وقع الحادث خارج فترة سريان الوثيقة.",
    ),
    "The schedule does not include collision damage.": (
        "Les conditions particulières ne couvrent pas les dommages par collision.",
        "لا يشمل جدول الوثيقة أضرار التصادم.",
    ),
    "Collision meets the reviewed terms and supporting evidence requirements.": (
        "La collision remplit les conditions de garantie et les justificatifs requis sont présents.",
        "استوفى التصادم شروط التغطية وتوفرت المستندات الداعمة.",
    ),
    "Conflicting repair amounts.": (
        "Les montants de réparation divergent.",
        "تتعارض مبالغ الإصلاح.",
    ),
    "Supporting observations are missing.": (
        "Des éléments justificatifs manquent.",
        "بعض الأدلة الداعمة مفقودة.",
    ),
    "Conflicting incident facts.": (
        "Les déclarations sur le sinistre se contredisent.",
        "تتعارض المعلومات المتعلقة بالحادث.",
    ),
}


def coverage_reason(store, lang):
    reason = store.coverage_finding.reason
    if reason in REASONS:
        return (reason, *REASONS[reason])[("en", "fr", "ar").index(lang)]
    return reason if lang == "en" else ""


def compose_letter(row, store, decision, lang):
    """The model may arrange approved paragraphs. The facts and customer vocabulary are closed."""
    import os
    from .. import provider
    from ..models import Model

    class Layout(Model):
        paragraph_order: list[int]

    result = letter(row, store, decision, lang)
    paragraphs = result["body"].split("\n\n")
    standard = list(range(len(paragraphs)))
    alternative = standard.copy()
    # Only two factual detail paragraphs may swap; preserve greeting, disposition and next steps.
    if len(paragraphs) >= 7:
        alternative[3], alternative[4] = alternative[4], alternative[3]
    mode = "template"
    model = None
    if os.getenv("GEMINI_API_KEY") and os.getenv("GEMINI_MODEL"):
        try:
            workflow = provider.structured_workflow(Layout)
            model = provider.verified_model()
            layout = Layout.model_validate(
                workflow.invoke(
                    [
                        (
                            "system",
                            "Select one of the offered paragraph orders for a professional letter. Return only its integer order.",
                        ),
                        (
                            "human",
                            f"Language {lang}. Category {result['category']}. Available orders {standard} and {alternative}.",
                        ),
                    ]
                )
            )
            if layout.paragraph_order not in (standard, alternative):
                raise ValueError("unapproved_letter_layout")
            result["body"] = "\n\n".join(paragraphs[i] for i in layout.paragraph_order)
            mode = "gemini_layout"
        except Exception:
            mode = "template_fallback"
    return {**result, "mode": mode, "model": model if mode == "gemini_layout" else None}
