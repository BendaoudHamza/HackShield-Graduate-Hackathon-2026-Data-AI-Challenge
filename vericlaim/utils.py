"""Petites fonctions partagees."""
import re
from datetime import date


def slug(text: str) -> str:
    """Texte -> fragment d'identifiant valide pour un evidence_id ([a-z0-9-])."""
    s = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return s or "x"


def parse_date(value) -> date | None:
    """Accepte AAAA-MM-JJ ou JJ/MM/AAAA. Renvoie None si illisible."""
    if value is None:
        return None
    s = str(value).strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", s)
        if not m:
            return None
        d, mo, y = map(int, m.groups())
    try:
        return date(y, mo, d)
    except ValueError:
        return None
