"""Cross-check image evidences with the declaration and the repair estimate.

    assess_image_consistency(evidences: list[dict]) -> dict

Only structured evidences are read, never the raw files. Each anomaly gives a
reason a claims handler can read and the ``evidence_ids`` that justify it.

Zones are read from these optional attributes (the first one present wins):

* declaration, ``ev-form-incident``: ``damage_zone``, then ``description``;
* repair estimate, ``ev-doc-repair-estimate``: ``damage_zone``, then ``zone``.

When they are absent the zone is "indéterminée" and no contradiction is
raised for that source.

Rules
-----
* A photo that is missing, unreadable, invalid or of low quality is
  *required* when no other image of the claim is usable: the claim then needs
  a human review and the photo to request again is named. When another
  image is usable the problem is only reported (severity ``info``).
* A synthetic SVG annotation can contradict the declaration or the estimate
  in two distinct ways: damage marked on another zone
  (``damage_in_other_zone``), or a view of the declared zone stating "no
  notable damage" (``no_damage_on_declared_zone``). A view of another zone
  without damage is only an observation.
* A real photo only contributes its quality measures. Its zone and damage are
  always reported as "indéterminé"; detector candidates are ignored.
* Nothing here is a fraud signal: ``affects_fraud_score`` is always False.
  Contradictions call for a human review, citing clause C-01 (damage
  consistent with the declared event); missing evidence cites C-03.
"""

import re
import unicodedata


FAILED_PHOTO = {"missing", "invalid", "unreadable", "low_quality"}
QUALITY_LABELS = {
    "too_dark": "trop sombre",
    "too_small": "trop petite",
    "too_bright": "surexposée",
    "too_uniform": "sans détail exploitable",
}
STATUS_LABELS = {
    "missing": "absente",
    "unreadable": "illisible",
    "invalid": "invalide ou refusée",
    "low_quality": "de qualité insuffisante",
}
AREA_LABELS = {"front": "l'avant", "rear": "l'arrière", "left": "le côté gauche",
               "right": "le côté droit", "side": "un côté"}
NO_DAMAGE = ("aucun dommage", "sans dommage", "no damage", "no notable damage", "intact")

# Parts and the qualifiers that place them on the vehicle.
DOOR = r"portieres?|portes?|doors?"
WING = r"ailes?|wings?|fenders?"
BUMPER = r"pare[- ]?chocs?|bumpers?"
FRONT_PART = r"capot|hood|bonnet|calandre|grille|phares?|headlights?|pare[- ]?brise|windshield"
REAR_PART = r"coffre|hayon|trunk|tailgate|feux arriere|taillights?"
FRONT = r"avant|front|face|frontal"
REAR = r"arriere|rear|back"
LEFT = r"gauche|left"
RIGHT = r"droite?|right"
SIDE = r"lateral(?:e|es)?|side|cote|flanc"
SEGMENT_SPLIT = re.compile(r"\bet\b|\band\b|[,;:.\n]")


def assess_image_consistency(evidences: list[dict]) -> dict:
    """Return image observations and the anomalies found, with their evidence ids."""
    facts = {fact["evidence_id"]: fact for fact in evidences}
    clause = {
        fact["attributes"]["clause_id"]: fact["evidence_id"]
        for fact in evidences if "clause_id" in fact.get("attributes", {})
    }
    images = [fact for fact in evidences if fact.get("source_type") == "image"]
    usable = [img for img in images if img["attributes"].get("status") == "ok"]

    declared = _source_zone(facts.get("ev-form-incident"), ("damage_zone", "description"))
    estimated = _source_zone(facts.get("ev-doc-repair-estimate"), ("damage_zone", "zone"))
    references = [(name, ref) for name, ref in (("la déclaration", declared), ("le devis", estimated)) if ref["areas"]]

    anomalies, observations = [], []
    confirmed = False

    estimate_status = facts.get("ev-estimate-status")
    if estimate_status:
        anomalies.append(_anomaly(
            "estimate_unavailable", "review",
            f"{estimate_status['claim'].rstrip('.')}. La zone endommagée ne peut donc pas "
            "être recoupée avec un devis.",
            ["ev-estimate-status", clause.get("C-03")],
            "Demander le devis de réparation.",
        ))

    for image in images:
        attributes = image["attributes"]
        status = attributes.get("status")
        synthetic = bool(attributes.get("synthetic_annotation"))

        if status in FAILED_PHOTO:
            anomalies.append(_photo_anomaly(image, required=not usable, clause=clause))
            observations.append(_observation(image, None, "indéterminé"))
            continue

        if not synthetic:
            observations.append(_observation(image, None, "indéterminé",
                                             "Qualité suffisante ; zone et dommage non établis automatiquement."))
            continue

        texts = [attributes.get("title"), attributes.get("description"), *attributes.get("annotation_texts", [])]
        zone = _zone(" . ".join(t for t in texts if t))
        verdict = attributes.get("annotation_verdict")
        damage = {"damage_marked": "dommage marqué", "no_damage_declared": "aucun dommage notable"}.get(verdict, "indéterminé")
        observations.append(_observation(image, zone, damage))
        if not zone:
            continue

        for name, ref in references:
            matches = _compatible(zone, ref["areas"])
            source_id = ref["evidence_id"]
            cited = [source_id, image["evidence_id"], clause.get("C-01")]
            if verdict == "damage_marked" and matches:
                confirmed = True
            elif verdict == "no_damage_declared" and matches:
                anomalies.append(_anomaly(
                    "no_damage_on_declared_zone", "review",
                    f"{name.capitalize()} indique un dommage à {_areas(ref['areas'])} "
                    f"(« {ref['text']} »), mais l'illustration synthétique de cette zone indique "
                    f"« {_no_damage_text([*attributes.get('annotation_texts', []), *texts])} ».",
                    cited,
                    "Vérifier le dommage déclaré avec l'assuré et demander une photo de la zone.",
                ))
            elif verdict == "damage_marked" and not matches:
                anomalies.append(_anomaly(
                    "damage_in_other_zone", "review",
                    f"{name.capitalize()} situe le dommage à {_areas(ref['areas'])} "
                    f"(« {ref['text']} »), mais l'illustration synthétique marque un dommage "
                    f"sur {_areas(zone)}.",
                    cited,
                    "Faire confirmer la zone endommagée par l'assuré ou le garage.",
                ))

    review = [a for a in anomalies if a["severity"] == "review"]
    if any(a["code"] in ("no_damage_on_declared_zone", "damage_in_other_zone") for a in anomalies):
        status = "inconsistent"
    elif review:
        status = "insufficient"
    elif confirmed:
        status = "consistent"
    else:
        status = "undetermined"

    return {
        "status": status,
        "requires_human_review": bool(review),
        "affects_fraud_score": False,
        "declared_zone": _zone_report(declared),
        "estimate_zone": _zone_report(estimated),
        "anomalies": anomalies,
        "observations": observations,
    }


# --- Anomalies and observations ----------------------------------------------

def _anomaly(code, severity, reason, evidence_ids, action=None, requested_photo=None):
    return {
        "code": code,
        "severity": severity,
        "reason": reason,
        "evidence_ids": [i for i in evidence_ids if i],
        "action": action,
        "requested_photo": requested_photo,
    }


def _photo_anomaly(image, required, clause):
    attributes = image["attributes"]
    issues = [QUALITY_LABELS.get(code, code) for code in attributes.get("quality_issues", [])]
    problem = ", ".join(issues) if issues else STATUS_LABELS.get(attributes.get("status"), attributes.get("status"))
    reference = image.get("source_ref")
    if required:
        return _anomaly(
            "required_photo_unusable", "review",
            f"La photo {reference} est {problem} : aucune autre image ne permet de vérifier le dommage.",
            [image["evidence_id"], clause.get("C-03")],
            f"Redemander la photo {reference}.",
            reference,
        )
    return _anomaly(
        "optional_photo_unusable", "info",
        f"La photo {reference} est {problem}, mais d'autres images exploitables figurent au dossier.",
        [image["evidence_id"]],
        f"Facultatif : redemander la photo {reference}.",
        reference,
    )


def _observation(image, zone, damage, note=None):
    attributes = image["attributes"]
    return {
        "evidence_id": image["evidence_id"],
        "source_ref": image.get("source_ref"),
        "kind": "synthetic_annotation" if attributes.get("synthetic_annotation") else "real_photo",
        "quality": attributes.get("status"),
        "zone": _areas(zone) if zone else "indéterminée",
        "damage": damage,
        "note": note,
    }


# --- Zones -------------------------------------------------------------------

def _source_zone(fact, keys):
    attributes = (fact or {}).get("attributes", {})
    for key in keys:
        text = attributes.get(key)
        if isinstance(text, str) and text.strip():
            return {"evidence_id": fact["evidence_id"], "text": text.strip(), "areas": _zone(text)}
    return {"evidence_id": (fact or {}).get("evidence_id"), "text": None, "areas": set()}


def _zone(text):
    """Map a free-text location (FR or EN) to areas: front, rear, left, right, side."""
    areas = set()
    for segment in SEGMENT_SPLIT.split(_normalize(text)):
        front, rear = _has(FRONT, segment), _has(REAR, segment)
        left, right = _has(LEFT, segment), _has(RIGHT, segment)
        lateral = {"left"} if left else {"right"} if right else set()
        if _has(DOOR, segment):
            areas |= lateral or {"side"}
        elif _has(WING, segment):
            areas |= (lateral or {"side"}) | ({"front"} if front else {"rear"} if rear else set())
        elif _has(BUMPER, segment):
            areas |= {"front"} if front else {"rear"} if rear else set()
        elif _has(FRONT_PART, segment):
            areas.add("front")
        elif _has(REAR_PART, segment):
            areas.add("rear")
        else:
            if front:
                areas.add("front")
            if rear:
                areas.add("rear")
            areas |= lateral
            if _has(SIDE, segment) and not lateral:
                areas.add("side")
    if "side" in areas and areas & {"left", "right"}:
        areas.discard("side")
    return areas


def zone_of(text):
    """Public helper: areas named in a free-text location."""
    return _zone(text)


def zones_compatible(zone, other):
    """Public helper: True when two non-empty zones overlap."""
    return bool(zone) and bool(other) and _compatible(zone, other)


def _compatible(zone, other):
    for a in zone:
        for b in other:
            if a == b or ("side" in (a, b) and {a, b} <= {"side", "left", "right"}):
                return True
    return False


def _zone_report(source):
    return {
        "evidence_id": source["evidence_id"] if source["text"] else None,
        "text": source["text"],
        "zone": _areas(source["areas"]) if source["areas"] else "indéterminée",
    }


def _areas(areas):
    order = ["front", "rear", "left", "right", "side"]
    return " et ".join(AREA_LABELS[a] for a in order if a in areas)


def _no_damage_text(texts):
    for text in texts:
        if text and any(p in _normalize(text) for p in NO_DAMAGE):
            return text
    return "aucun dommage notable"


def _has(pattern, text):
    return re.search(rf"\b(?:{pattern})\b", text) is not None


def _normalize(text):
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()
