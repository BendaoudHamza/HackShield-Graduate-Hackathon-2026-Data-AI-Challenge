"""Controles purs (CODE) sur le texte ecrit par le LLM de l'arbitre.

Aucun import du projet : ces fonctions sont testables seules.
- normalize : remplace les tirets typographiques (U+2010..2015, U+2212) par '-'.
- ids_in    : extrait les identifiants cites dans un texte (ev-... et C-xx).
- check_content : refuse un texte qui accuse, ou qui contient une date ou un nombre
  absents des donnees que le LLM a recues.
"""
from __future__ import annotations

import re
from typing import Optional

_DASHES = re.compile(r"[‐-―−﹘﹣－]")
_ID = re.compile(r"\b(?:ev-[a-z0-9-]*[a-z0-9]|[Cc]-\d{2})\b")
# identifiants a retirer avant de compter les nombres : preuves, clauses, numeros de police
_REFS = re.compile(r"\bev-[a-z0-9-]*[a-z0-9]\b|\b[Cc]-\d{2}\b|\b[A-Z]{2,}(?:-[A-Z0-9]+)+\b")
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_NUM = re.compile(r"\d{1,3}(?:[   ]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?")
_ACCUSATION = re.compile(r"fraudeu|frauduleu|escroc|menteu|mensong|malhonn", re.IGNORECASE)


def normalize(text: str) -> str:
    return _DASHES.sub("-", text)


def ids_in(text: str) -> list[str]:
    """Identifiants ecrits dans le texte. `c-01` est ramene a `C-01`, `ev-...` reste en minuscules."""
    return [i if i.startswith("ev-") else i.upper() for i in _ID.findall(normalize(text))]


def numbers_in(text: str) -> set[float]:
    out: set[float] = set()
    for raw in _NUM.findall(text):
        try:
            out.add(float(re.sub(r"[   ]", "", raw).replace(",", ".")))
        except ValueError:
            pass
    return out


def check_content(text: str, corpus: str) -> Optional[str]:
    """None si le texte est acceptable, sinon la raison du refus (reutilisable dans un prompt)."""
    if _ACCUSATION.search(text):
        return "le texte accuse quelqu'un de fraude"
    known_dates = set(_DATE.findall(corpus))
    for d in _DATE.findall(text):
        if d not in known_dates:
            return f"la date {d} n'est pas dans les donnees"
    stripped = _REFS.sub(" ", _DATE.sub(" ", text))
    unknown = sorted(numbers_in(stripped) - numbers_in(corpus))
    if unknown:
        return f"le nombre {unknown[0]:g} n'est pas dans les donnees"
    return None