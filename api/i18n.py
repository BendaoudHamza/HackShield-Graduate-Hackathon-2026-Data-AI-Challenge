# ruff: noqa: E501  (text catalogue: full sentences stay on one line for translators)
"""Client-facing texts in English and French (the client view's only source of wording).

Every string here is a fixed, plain-language template: none mentions a score, a risk indicator, a
rule code or an evidence ID, and the client-view leak test runs on both languages.
"""

import re
import unicodedata
from datetime import date
from typing import Literal

Lang = Literal["en", "fr"]
LANGS: tuple[Lang, ...] = ("en", "fr")

TEXTS: dict[Lang, dict[str, str | list[str]]] = {
    "en": {
        "covered_title": "Good news: your claim is covered",
        "covered_by_handler": "A member of our claims team reviewed your claim and approved it.",
        "covered_by_handler_next": ["Your letter will confirm the amount we pay."],
        "covered_message": (
            "We checked your claim against your policy and the repair is covered. We pay {payable}: the "
            "repair cost we can accept ({base}) minus your deductible ({deductible})."
        ),
        "covered_next": [
            "You will receive the payment by bank transfer, usually within a few working days.",
            "Keep your repair invoice.",
        ],
        "photo_shows": "What your photo shows: {kinds}.",
        "not_covered_title": "Your claim is not covered",
        "not_covered_by_handler": (
            "A member of our claims team reviewed your claim. It is not covered by your policy."
        ),
        "excluded": "Your policy does not cover {kind}.",
        "not_in_coverage": "Your policy does not include cover for {kind}.",
        "outside_period": (
            "The incident happened on {date}, which is outside your policy's period of cover "
            "({start} to {end})."
        ),
        "not_covered_generic": "Based on the information provided, the incident is not covered by your policy.",
        "not_covered_next": [
            "If you think this is a mistake, reply to your letter with any document that could help."
        ],
        "documents_title": "We need a few more documents",
        "documents_message": (
            "A member of our claims team looked at your claim and needs more information to decide."
        ),
        "documents_fallback": "Any document that shows the damage and its repair cost",
        "documents_next": [
            "Send the documents below by replying to your letter.",
            "We will then finish our review.",
        ],
        "check_title": "Additional check by our team",
        "policy_not_found_message": (
            "We could not find your policy: a claims handler will check your claim and contact you."
        ),
        "check_message": (
            "A member of our claims team will review your claim. This is a normal step when some "
            "information cannot be confirmed automatically. It says nothing about you."
        ),
        "check_next": [
            "A claims handler looks at your file, usually within a few working days.",
            "We contact you if we need anything else.",
            "You then receive our decision by letter.",
        ],
        "step_received": "Received",
        "step_documents": "Documents checked",
        "step_decision": "Decision",
        "notice": "Your files are processed locally in this prototype. Demo data only.",
        "letter_head": "Draft letter (prototype, demo data)",
        "letter_greeting": "Dear policyholder,",
        "letter_clause": "The part of your policy that applies is: {clauses}.",
        "letter_clauses": "The parts of your policy that apply are: {clauses}.",
        "letter_documents": "Documents that would help:",
        "letter_next": "What happens next:",
        "letter_reference": "Your claim reference: {claim_id}.",
        "letter_closing": "Kind regards,",
        "letter_signature": "Claims team",
        "this_incident": "this type of incident",
        "other": "other",
    },
    "fr": {
        "covered_title": "Bonne nouvelle : votre sinistre est couvert",
        "covered_by_handler": "Un membre de notre équipe sinistres a examiné votre dossier et l'a accepté.",
        "covered_by_handler_next": ["Votre courrier confirmera le montant versé."],
        "covered_message": (
            "Nous avons vérifié votre dossier par rapport à votre contrat : la réparation est couverte. "
            "Nous versons {payable} : le coût de réparation retenu ({base}) moins votre franchise ({deductible})."
        ),
        "covered_next": [
            "Vous recevrez le paiement par virement, en général sous quelques jours ouvrés.",
            "Conservez votre facture de réparation.",
        ],
        "photo_shows": "Ce que montre votre photo : {kinds}.",
        "not_covered_title": "Votre sinistre n'est pas couvert",
        "not_covered_by_handler": (
            "Un membre de notre équipe sinistres a examiné votre dossier. Il n'est pas couvert par votre contrat."
        ),
        "excluded": "Votre contrat ne couvre pas {kind}.",
        "not_in_coverage": "Votre contrat n'inclut pas de garantie pour {kind}.",
        "outside_period": (
            "Le sinistre a eu lieu le {date}, en dehors de la période de garantie de votre contrat "
            "(du {start} au {end})."
        ),
        "not_covered_generic": "D'après les informations fournies, le sinistre n'est pas couvert par votre contrat.",
        "not_covered_next": [
            "Si vous pensez qu'il s'agit d'une erreur, répondez à votre courrier avec tout document utile."
        ],
        "documents_title": "Il nous faut quelques documents supplémentaires",
        "documents_message": (
            "Un membre de notre équipe sinistres a examiné votre dossier et a besoin d'informations "
            "complémentaires pour décider."
        ),
        "documents_fallback": "Tout document montrant les dommages et leur coût de réparation",
        "documents_next": [
            "Envoyez les documents ci-dessous en répondant à votre courrier.",
            "Nous terminerons ensuite l'examen de votre dossier.",
        ],
        "check_title": "Vérification complémentaire par notre équipe",
        "policy_not_found_message": (
            "Nous n'avons pas pu retrouver votre contrat : un gestionnaire va vérifier votre dossier et vous "
            "recontacter."
        ),
        "check_message": (
            "Un membre de notre équipe sinistres va examiner votre dossier. C'est une étape normale lorsque "
            "certaines informations ne peuvent pas être confirmées automatiquement. Cela ne dit rien sur vous."
        ),
        "check_next": [
            "Un gestionnaire examine votre dossier, généralement sous quelques jours ouvrés.",
            "Nous vous contactons si nous avons besoin d'autre chose.",
            "Vous recevez ensuite notre décision par courrier.",
        ],
        "step_received": "Reçu",
        "step_documents": "Documents vérifiés",
        "step_decision": "Décision",
        "notice": "Vos fichiers sont traités localement dans ce prototype. Données de démonstration uniquement.",
        "letter_head": "Projet de courrier (prototype, données de démonstration)",
        "letter_greeting": "Madame, Monsieur,",
        "letter_clause": "La clause de votre contrat qui s'applique : {clauses}.",
        "letter_clauses": "Les clauses de votre contrat qui s'appliquent : {clauses}.",
        "letter_documents": "Documents utiles :",
        "letter_next": "Prochaines étapes :",
        "letter_reference": "Référence de votre dossier : {claim_id}.",
        "letter_closing": "Cordialement,",
        "letter_signature": "Le service sinistres",
        "this_incident": "ce type de sinistre",
        "other": "autre",
    },
}

INCIDENT_LABELS: dict[Lang, dict[str, str]] = {
    "en": {
        "collision": "a collision",
        "glass": "glass damage",
        "glass_breakage": "glass damage",
        "theft": "a theft",
        "vandalism": "vandalism",
        "hail": "hail damage",
        "mechanical_failure": "a mechanical failure",
        "breakdown": "a breakdown",
        "engine_failure": "an engine failure",
        "third_party": "damage to a third party",
    },
    "fr": {
        "collision": "une collision",
        "glass": "un bris de glace",
        "glass_breakage": "un bris de glace",
        "theft": "un vol",
        "vandalism": "du vandalisme",
        "hail": "des dégâts de grêle",
        "mechanical_failure": "une panne mécanique",
        "breakdown": "une panne",
        "engine_failure": "une panne moteur",
        "third_party": "des dommages causés à un tiers",
    },
}

# Short claim titles shown in every claim list (client demo loader, handler queue, audit selector).
# One table, derived from the declared incident: the first row whose type and description pattern
# match wins (the description is lower-cased and accent-free before matching). A title describes the
# INCIDENT as declared, never the outcome and never a suspicion.
INCIDENT_TITLES: list[tuple[str | None, str, str, str]] = [
    # (incident type or None for any, description regex, French, English)
    ("mechanical_failure", r"engine|moteur", "Panne moteur", "Engine failure"),
    ("mechanical_failure", r"gearbox|boite de vitesses", "Panne de boîte de vitesses", "Gearbox failure"),
    (
        None,
        r"accrochage .*parking|scrape .*car park",
        "Accrochage latéral sur un parking",
        "Side scrape in a car park",
    ),
    (
        None,
        r"(lateral|side|choc lateral).*(parking|stationnement)",
        "Choc latéral lors d'un stationnement",
        "Side impact while parking",
    ),
    (
        None,
        r"front impact at low speed|choc avant a faible vitesse",
        "Choc avant à faible vitesse",
        "Low-speed front impact",
    ),
    (
        None,
        r"overnight|de nuit",
        "Dégâts importants après un incident de nuit",
        "Major damage after an overnight incident",
    ),
    (None, r"rear-end|choc arriere", "Choc arrière à un feu rouge", "Rear-end contact at a traffic light"),
    (
        None,
        r"traffic light.*dent|feu rouge.*enfonce",
        "Choc à un feu rouge, panneau enfoncé",
        "Hit at a traffic light, dented panel",
    ),
    (
        None,
        r"car park.*side|parking.*cote",
        "Dégâts importants sur le côté après une collision sur un parking",
        "Major side damage after a collision in a car park",
    ),
    (
        None,
        r"reversing|marche arriere",
        "Collision en marche arrière en quittant une place",
        "Collision while reversing out of a parking space",
    ),
    (None, r"roundabout|rond-point", "Accrochage dans un rond-point", "Side contact in a roundabout"),
    (
        None,
        r"severe impact.*side|choc important.*cote",
        "Choc important sur le côté du véhicule",
        "Severe impact on the side of the vehicle",
    ),
    (
        None,
        r"muret|low wall",
        "Choc avant contre un muret en manœuvre",
        "Front impact against a low wall while manoeuvring",
    ),
]
# Fallback when no row matches (a claim typed in the web form): the incident type alone.
INCIDENT_TYPE_TITLES: dict[str, tuple[str, str]] = {
    "collision": ("Collision", "Collision"),
    "glass": ("Bris de glace", "Glass damage"),
    "glass_breakage": ("Bris de glace", "Glass damage"),
    "theft": ("Vol", "Theft"),
    "vandalism": ("Vandalisme", "Vandalism"),
    "hail": ("Dégâts de grêle", "Hail damage"),
    "mechanical_failure": ("Panne mécanique", "Mechanical failure"),
    "breakdown": ("Panne", "Breakdown"),
    "engine_failure": ("Panne moteur", "Engine failure"),
    "third_party": ("Dommages causés à un tiers", "Damage to a third party"),
}
WITH_PHOTO = {"fr": " (avec photo)", "en": " (with photo)"}
DEFAULT_TITLE = {"fr": "Sinistre automobile", "en": "Car insurance claim"}


def _fold(value: str) -> str:
    return unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()


def claim_title(
    incident_type: str | None, description: str | None, with_photo: bool = False
) -> dict[str, str]:
    """{"fr": ..., "en": ...} title of a claim, from its declared incident (see INCIDENT_TITLES)."""
    kind, text_ = _fold(incident_type or ""), _fold(description or "")
    title = dict(DEFAULT_TITLE)
    for row_type, pattern, fr, en in INCIDENT_TITLES:
        if (row_type is None or row_type == kind) and re.search(pattern, text_):
            title = {"fr": fr, "en": en}
            break
    else:
        if kind in INCIDENT_TYPE_TITLES:
            fr, en = INCIDENT_TYPE_TITLES[kind]
            title = {"fr": fr, "en": en}
    if with_photo:
        title = {lang: value + WITH_PHOTO[lang] for lang, value in title.items()}
    return title


# Damage seen on a photo, in plain words (the detector's class names are the keys).
DAMAGE_WORDS: dict[Lang, dict[str, str]] = {
    "en": {
        "scratch": "a scratch",
        "dent": "a dent",
        "crack": "a cracked panel",
        "missing_part": "a missing part",
        "broken_lamp": "a broken light",
        "puncture": "a hole in a panel",
        "broken_glass": "broken glass",
    },
    "fr": {
        "scratch": "une rayure",
        "dent": "une bosse",
        "crack": "un élément fendu",
        "missing_part": "une pièce manquante",
        "broken_lamp": "un feu cassé",
        "puncture": "un élément percé",
        "broken_glass": "une vitre brisée",
    },
}


def join_plain(lang: Lang, items: list[str]) -> str:
    """'a', 'a and b', 'a, b and c' (French: 'et'), without quotes."""
    word = " et " if lang == "fr" else " and "
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + word + items[-1]


# Documents a client may be asked for (English text is the key).
DOCUMENTS_FR = {
    "A short description of what happened": "Une courte description de ce qui s'est passé",
    "Clear photos that show the damage": "Des photos nettes qui montrent les dommages",
    "A repair quote that shows the total amount": "Un devis de réparation qui indique le montant total",
    "A readable copy of your repair quote (PDF or text file)": (
        "Une copie lisible de votre devis de réparation (PDF ou fichier texte)"
    ),
    "Clear photos of the damage (JPG or PNG)": "Des photos nettes des dommages (JPG ou PNG)",
    "Your policy number, as shown on your policy certificate": (
        "Votre numéro de contrat, tel qu'il figure sur votre attestation"
    ),
    "The exact date of the incident": "La date exacte du sinistre",
    "Your policy certificate showing its start and end dates": (
        "Votre attestation d'assurance avec ses dates de début et de fin"
    ),
    "Your original repair quote, with the garage's name and the date": (
        "Votre devis de réparation original, avec le nom du garage et la date"
    ),
    "Photos of every damaged area, from close up and from a few steps away": (
        "Des photos de chaque zone endommagée, de près et avec un peu de recul"
    ),
    "Any report of the incident you may have, such as an accident report form": (
        "Tout document décrivant le sinistre, par exemple un constat amiable"
    ),
    "Any document that shows the damage and its repair cost": (
        "Tout document montrant les dommages et leur coût de réparation"
    ),
}

# Client-facing clause titles (the contract is written in English).
CLAUSE_TITLES_FR = {
    "C-01": "Dommages collision",
    "C-02": "Panne mécanique",
    "C-03": "Justificatifs",
    "C-05": "Franchise",
}

_MONTHS_FR = [
    "janv.",
    "févr.",
    "mars",
    "avr.",
    "mai",
    "juin",
    "juil.",
    "août",
    "sept.",
    "oct.",
    "nov.",
    "déc.",
]


def text(lang: Lang, key: str, **values: object) -> str:
    template = TEXTS[lang][key]
    assert isinstance(template, str)
    return template.format(**values)


def lines(lang: Lang, key: str) -> list[str]:
    value = TEXTS[lang][key]
    assert isinstance(value, list)
    return list(value)


def document(lang: Lang, english: str) -> str:
    return DOCUMENTS_FR.get(english, english) if lang == "fr" else english


def join(lang: Lang, items: list[str]) -> str:
    """'A', 'A and B', 'A, B and C' (French: 'et'), with each title in quotes."""
    quoted = [f"« {i} »" if lang == "fr" else f'"{i}"' for i in items]
    word = " et " if lang == "fr" else " and "
    return quoted[0] if len(quoted) == 1 else ", ".join(quoted[:-1]) + word + quoted[-1]


_MONTHS_FR_LONG = [
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
]  # fmt: skip
_MONTHS_EN = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]  # fmt: skip

# What a contract covers, in the client's words (policies.json "coverage" keys).
COVERAGE: dict[Lang, dict[str, str]] = {
    "en": {
        "collision_damage": "collision",
        "theft": "theft",
        "glass": "glass breakage",
        "third_party_liability": "third-party liability only",
    },
    "fr": {
        "collision_damage": "collision",
        "theft": "vol",
        "glass": "bris de glace",
        "third_party_liability": "responsabilité civile uniquement",
    },
}


# Client-side display numbers. The POL-* references come from the organisers' synthetic data and stay
# unchanged everywhere else (data, decisions, tests, evaluation, handler and audit pages); the client
# sees "Contrat auto n° 1". One mapping, stable: a new policy gets the next free number.
POLICY_NUMBERS: dict[str, int] = {
    "POL-SYN-AUTO-001": 1,
    "POL-SYN-AUTO-002": 2,
    "POL-SYN-AUTO-003": 3,
    "POL-SYN-AUTO-004": 4,
    "POL-PHO-001": 5,
    "POL-PHO-002": 6,
    "POL-PHO-003": 7,
}
POLICY_NAME: dict[Lang, str] = {"fr": "Contrat auto n° {n}", "en": "Car policy no. {n}"}
# The formula (product tier) of a policy, from policies.json "product" ("auto-premium"...): the client's
# picker groups the policies by it. The coverage set is the fallback for an unknown product.
FORMULA_ORDER = ("premium", "standard", "basic")
FORMULAS: dict[str, dict[Lang, str]] = {
    "premium": {"fr": "Tous risques", "en": "Comprehensive"},
    "standard": {"fr": "Dommages collision", "en": "Collision cover"},
    "basic": {"fr": "Au tiers", "en": "Third party"},
}
_FORMULA_BY_COVERAGE = {
    frozenset({"collision_damage", "theft", "glass"}): "premium",
    frozenset({"collision_damage"}): "standard",
    frozenset({"third_party_liability"}): "basic",
}


def policy_formula(product: str | None, coverage: list[str] | None) -> str | None:
    """ "premium" / "standard" / "basic", or None when neither the product nor the cover says."""
    tier = (product or "").rsplit("-", 1)[-1]
    return tier if tier in FORMULAS else _FORMULA_BY_COVERAGE.get(frozenset(coverage or []))


def policy_name(policy_id: str | None, lang: Lang) -> str | None:
    """ "Contrat auto n° 1" for a known policy, None otherwise (a typed reference is shown as typed)."""
    n = POLICY_NUMBERS.get(policy_id or "")
    return POLICY_NAME[lang].format(n=n) if n else None


def policy_label(policy_id: str, coverage: list[str] | None, lang: Lang, product: str | None = None) -> str:
    """What the client picks and reads: "Tous risques · Contrat auto n° 1"."""
    name = policy_name(policy_id, lang) or policy_id
    formula = policy_formula(product, coverage)
    return f"{FORMULAS[formula][lang]} · {name}" if formula else name


def coverage_text(coverage: list[str] | None, lang: Lang) -> str | None:
    """What a contract covers, e.g. "Collision, vol, bris de glace" (once per formula in the picker)."""
    if not coverage:
        return None
    covers = ", ".join(COVERAGE[lang].get(c, c.replace("_", " ")) for c in coverage)
    return covers[:1].upper() + covers[1:]


def policy_terms(deductible: float | None, start: date | None, lang: Lang) -> str | None:
    """What differs between contracts of one formula: the deductible ("sans franchise") and the start
    date when it is not 1 January, e.g. "franchise 750 € · depuis le 1er juin 2026"."""
    parts = []
    if deductible is not None:
        amount = f"{deductible:,.0f}" if deductible == int(deductible) else f"{deductible:,.2f}"  # 1,250.50
        if lang == "fr":
            fr_amount = amount.replace(",", " ").replace(".", ",")  # 1 250,50
            parts.append("sans franchise" if deductible == 0 else f"franchise {fr_amount} €")
        else:
            parts.append("no deductible" if deductible == 0 else f"€{amount} deductible")
    if start and (start.month, start.day) != (1, 1):
        if lang == "fr":
            day = "1er" if start.day == 1 else str(start.day)
            parts.append(f"depuis le {day} {_MONTHS_FR_LONG[start.month - 1]} {start.year}")
        else:
            parts.append(f"from {start.day} {_MONTHS_EN[start.month - 1]} {start.year}")
    return " · ".join(parts) or None


def policy_description(
    coverage: list[str] | None, deductible: float | None, start: date | None, lang: Lang
) -> str | None:
    """A contract in plain words: what it covers, the deductible, and the start date when it is not
    1 January, e.g. "Collision, vol, bris de glace · franchise 300 €"."""
    covers = coverage_text(coverage, lang)
    if covers is None:
        return None
    terms = policy_terms(deductible, start, lang)
    return f"{covers} · {terms}" if terms else covers


def fmt_date(value: date | None, lang: Lang) -> str | None:
    if value is None:
        return None
    if lang == "fr":
        return f"{value.day} {_MONTHS_FR[value.month - 1]} {value.year}"
    return value.strftime("%d %b %Y").lstrip("0")


def fmt_eur(value: float | None, lang: Lang) -> str:
    if value is None:
        return "-"
    s = f"{value:,.2f}".replace(",", " ")
    return (s.replace(".", ",") if lang == "fr" else s) + " EUR"
