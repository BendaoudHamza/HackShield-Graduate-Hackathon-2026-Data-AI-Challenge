"""Classify claim text before the fixed extraction graph runs."""

import os
import re
from functools import lru_cache

from .schemas import ClaimClassification, IncidentInput


@lru_cache(maxsize=1)
def _classifier():
    from transformers import pipeline

    model = os.environ["VERICLAIM_NLI_MODEL"]
    return pipeline("zero-shot-classification", model=model, device=-1)


def classify(incident: IncidentInput, offline: bool = False) -> ClaimClassification:
    declared = incident.type.lower()
    outside = re.search(r"\b(home insurance|house fire|property damage to my house|kitchen flood|travel insurance|medical bill|assurance habitation|incendie de maison)\b", incident.description, re.I)
    domain = "out_of_domain" if outside or declared in {"home", "travel", "health", "property"} else "auto"
    if offline or not os.getenv("VERICLAIM_NLI_MODEL"):
        return ClaimClassification(label=declared, method="declared", domain=domain)
    labels = {"collision": "vehicle collision", "mechanical_failure": "mechanical breakdown",
              "other": "another automobile insurance incident", "out_of_domain": "a non-automobile insurance claim"}
    try:
        result = _classifier()(incident.description, list(labels.values()),
                               hypothesis_template="This claim concerns a {}.")
        label = next(key for key, value in labels.items() if value == result["labels"][0])
        return ClaimClassification(label=label, method="zero_shot", domain="out_of_domain" if label == "out_of_domain" else domain, score=result["scores"][0])
    except Exception:
        return ClaimClassification(label=declared, method="unavailable")
