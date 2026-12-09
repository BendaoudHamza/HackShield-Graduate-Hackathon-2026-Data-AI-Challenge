"""Detection and transcription metrics. Pure functions, unit-tested."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

Box = tuple[float, float, float, float]  # normalized x_min, y_min, x_max, y_max


def iou(a: Box, b: Box) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


@dataclass
class MatchResult:
    true_positives: int
    false_positives: int
    false_negatives: int
    pairs: list[tuple[int, int, float]]  # (predicted index, gold index, IoU)


def match(predicted: list[Box], gold: list[Box], threshold: float = 0.5) -> MatchResult:
    """Greedy one-to-one matching by descending IoU, as in the usual detection protocol."""
    candidates = sorted(
        ((iou(p, g), i, j) for i, p in enumerate(predicted) for j, g in enumerate(gold)),
        reverse=True,
    )
    used_p: set[int] = set()
    used_g: set[int] = set()
    pairs = []
    for score, i, j in candidates:
        if score < threshold:
            break
        if i in used_p or j in used_g:
            continue
        used_p.add(i)
        used_g.add(j)
        pairs.append((i, j, round(score, 4)))
    tp = len(pairs)
    return MatchResult(tp, len(predicted) - tp, len(gold) - tp, pairs)


def prf(tp: int, fp: int, fn: int) -> dict[str, float | None]:
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision is not None and recall is not None and precision + recall
        else None
    )
    r = lambda v: None if v is None else round(v, 4)  # noqa: E731
    return {"precision": r(precision), "recall": r(recall), "f1": r(f1)}


def _edit_distance(a: list[str], b: list[str]) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def normalize_text(text: str) -> str:
    """Case-fold, drop punctuation and Arabic diacritics, collapse spaces. Letters of
    every script are kept, so French and Arabic are compared in their own words."""
    text = unicodedata.normalize("NFKC", text).casefold()
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def wer(reference: str, hypothesis: str) -> float | None:
    ref = normalize_text(reference).split()
    if not ref:
        return None
    return round(_edit_distance(ref, normalize_text(hypothesis).split()) / len(ref), 4)


def cer(reference: str, hypothesis: str) -> float | None:
    ref = list(normalize_text(reference).replace(" ", ""))
    if not ref:
        return None
    return round(_edit_distance(ref, list(normalize_text(hypothesis).replace(" ", ""))) / len(ref), 4)
