"""Text normalization and tokenization for the lexical (BM25) retriever.

Deliberately small and dependency-free: lowercase, strip accents, split on non-alphanumeric
characters (so ``collision_damage`` gives ``collision`` + ``damage``), drop French and English
stopwords, then apply a light suffix stemmer so that ``covered``/``cover`` or
``estimated``/``estimate`` match.
"""

from __future__ import annotations

import re
import unicodedata

_TOKEN = re.compile(r"[a-z0-9]+")

_EN_STOPWORDS = (
    "a", "all", "an", "and", "any", "are", "as", "at", "be", "been", "by", "do", "does",
    "for", "from", "has", "have", "if", "in", "into", "is", "it", "its", "no", "not", "of",
    "on", "or", "that", "the", "their", "there", "this", "to", "was", "were", "when",
    "which", "while", "with", "without",
)  # fmt: skip
_FR_STOPWORDS = (
    "au", "aux", "avec", "ce", "ces", "cette", "d", "dans", "de", "des", "dont", "du",
    "elle", "elles", "en", "est", "et", "il", "ils", "l", "la", "le", "les", "leur",
    "leurs", "lors", "ne", "ou", "par", "pas", "pour", "qui", "que", "quoi", "sa", "sans",
    "ses", "son", "sont", "sur", "un", "une",
)  # fmt: skip

#: Small English + French stopword list (accents already stripped).
STOPWORDS: frozenset[str] = frozenset(_EN_STOPWORDS + _FR_STOPWORDS)

#: Suffixes removed by :func:`stem`, longest first.
_SUFFIXES = ("ing", "ed", "es", "s")


def normalize(text: str) -> str:
    """Lowercase ``text`` and remove accents (``é`` -> ``e``)."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def stem(token: str) -> str:
    """Very light stemmer: drop one common suffix, then a final ``e`` (``damaged`` -> ``damag``).

    Only applied to tokens longer than 4 characters, so short words and ids are untouched.
    """
    if len(token) <= 4 or token.isdigit():
        return token
    for suffix in _SUFFIXES:
        if token.endswith(suffix) and len(token) - len(suffix) >= 3 and not token.endswith("ss"):
            token = token[: -len(suffix)]
            break
    if len(token) > 4 and token.endswith("e"):
        token = token[:-1]
    return token


def tokenize(text: str) -> list[str]:
    """Turn ``text`` into BM25 tokens (normalized, stopwords removed, stemmed)."""
    return [stem(t) for t in _TOKEN.findall(normalize(text)) if t not in STOPWORDS and len(t) > 1]
