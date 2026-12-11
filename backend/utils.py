"""Shared deterministic validation, normalization, and confinement helpers."""

from __future__ import annotations

import math
import re
import tempfile
from collections.abc import Iterable, Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any

from backend.config import get_uploads_dir

_REPO_ROOT = Path(__file__).resolve().parent.parent
_DATA_ROOT = (_REPO_ROOT / "data").resolve()
_SYNTHETIC_DATA_DIR = (_DATA_ROOT / "synthetic-dataset").resolve()
_ISO_DATE_ONLY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

CLAIM_ID_KEYS: tuple[str, ...] = ("claim_id", "id", "dossier_id", "numero_dossier")


def extract_claim_id(claim: Any) -> str:
    """Extract a claim identifier from canonical or French intake payloads."""
    if isinstance(claim, Mapping):
        for key in CLAIM_ID_KEYS:
            val = claim.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return "UNKNOWN"


def is_live_letter_source(letter_source: str) -> bool:
    """Return True if the draft letter was produced by a live LLM backend."""
    return letter_source == "llm" or letter_source.startswith("ollama_llm:")


def allowed_file_roots() -> tuple[Path, ...]:
    """Return filesystem roots permitted for claim attachment reads."""
    return (
        _DATA_ROOT,
        (_REPO_ROOT / "results").resolve(),
        get_uploads_dir(),
        Path(tempfile.gettempdir()).resolve(),
    )


def resolve_confined_path(
    raw_path: str | None,
    *,
    allow_repo_files: bool = True,
) -> tuple[Path | None, str | None]:
    """Resolve an attachment path within allowed roots; return (path, error_state)."""
    if raw_path is None or not str(raw_path).strip():
        return None, None

    raw = Path(str(raw_path).strip())
    roots = allowed_file_roots()

    if raw.is_absolute():
        resolved = raw.resolve()
        if not any(resolved.is_relative_to(root) for root in roots):
            return None, "invalid_input"
        return resolved, None

    repo_candidate = (_REPO_ROOT / raw).resolve()
    syn_candidate = (_SYNTHETIC_DATA_DIR / raw).resolve()

    if raw.parts and raw.parts[0] == "..":
        if not syn_candidate.is_relative_to(_DATA_ROOT):
            return None, "invalid_input"
        return syn_candidate, None

    if not repo_candidate.is_relative_to(_REPO_ROOT):
        return None, "invalid_input"

    if allow_repo_files and repo_candidate.is_file():
        return repo_candidate, None
    if syn_candidate.is_relative_to(_DATA_ROOT) and syn_candidate.is_file():
        return syn_candidate, None

    return repo_candidate, None


def contains_keyword(text: str, keywords: Iterable[str]) -> bool:
    """Match Latin keywords on token boundaries; match other scripts as substrings."""
    for keyword in keywords:
        if not keyword:
            continue
        if keyword.isascii():
            pattern = rf"(?<![a-z0-9]){re.escape(keyword)}(?![a-z0-9])"
            if re.search(pattern, text):
                return True
        elif keyword in text:
            return True
    return False


def is_finite_number(value: Any) -> bool:
    """Return True if value is a finite int/float (excluding bool)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))


def parse_iso_date(value: Any) -> date | None:
    """Parse strict ISO date (YYYY-MM-DD) or ISO datetime string into date."""
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    if _ISO_DATE_ONLY_RE.match(raw):
        try:
            return date.fromisoformat(raw)
        except ValueError:
            return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def canonical_damage_zones(raw_zone: str | None) -> set[str]:
    """Map bilingual damage zone text into canonical vehicle side/end labels."""
    if not raw_zone:
        return set()
    lower = raw_zone.lower()
    zones: set[str] = set()

    has_left = contains_keyword(lower, ("left", "gauche", "أيسر", "ايسر", "يسار"))
    has_right = contains_keyword(lower, ("right", "droit", "droite", "أيمن", "ايمن", "يمين"))
    has_side_part = contains_keyword(
        lower,
        (
            "lateral",
            "latéral",
            "portiere",
            "portière",
            "door",
            "aile",
            "fender",
            "الباب",
            "باب",
            "الجناح",
            "جناح",
            "جانبي",
        ),
    )

    if has_left:
        zones.add("left_side")
    if has_right:
        zones.add("right_side")
    if has_side_part and not (has_left or has_right):
        zones.update(("left_side", "right_side"))

    has_front_word = contains_keyword(
        lower, ("front", "avant", "capot", "hood", "أمامي", "امامي")
    )
    has_rear_word = contains_keyword(
        lower, ("rear", "arriere", "arrière", "coffre", "trunk", "خلفي", "خلفية")
    )
    has_bumper = contains_keyword(
        lower, ("bumper", "pare-chocs", "pare chocs", "المصد", "صدام")
    )

    if has_front_word or (has_bumper and not has_rear_word):
        zones.add("front")
    if has_rear_word:
        zones.add("rear")

    return zones
