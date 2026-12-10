"""Constat amiable reader WITHOUT any LLM: local OCR boxes + form layout + ink detection.

Works on the Moroccan bilingual form (23 boxes) and on any constat where:
  * vehicle A values are written in the left column, vehicle B values in the right column;
  * French field labels are printed on the left (Marque, N° d'immatriculation, Ste d'assurances,
    N° de police, Conducteur, Permis...), vehicle B uses the same rows (symmetric form);
  * circumstance boxes sit next to the numbered circumstance labels (centre column), the A boxes
    on the left of the labels and the B boxes mirrored on the right.

Checked boxes are detected as coloured-ink marks (blue/black pen crosses are the norm on a
constat); signatures as ink in the signature band. Everything is HEURISTIC: confidence values
are priors (see PRIOR in extractors.py), never calibrated, and every field keeps its page and
position so a human can check it. A value that is not found stays null - nothing is guessed.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

import numpy as np

from .ocr import Line

# label regex (on normalised, space-free text) -> field name
# The patterns are deliberately loose: RapidOCR often drops accents and spaces or swaps
# letters on the small printed labels ("Ste d'assurances" -> "stedassurances",
# "N° de police" -> "ndepol1ce"), so each field has a few tolerant spellings.
ANCHORS = [
    ("marque", r"m\w{0,2}rque|quetype|marq"),
    ("immatriculation", r"imm?at|dimmatric|nrdimm|ndimm|matricu"),
    ("assure_nom", r"^assure"),
    ("assureur", r"stedas|assurances|ste.?d.?ass"),
    ("numero_police", r"police|pol[il1]ce|depol"),
    ("conducteur_nom", r"^conducteur"),
    ("numero_permis", r"permisdec|permisdeo|permisdu"),
]
# Distinctive word of each numbered circumstance line of the constat (1 = "heurtait l'arriere",
# 8 = "en stationnement"...). Used to find a row when OCR misses its printed number.
CASE_WORDS = {1: "heurt", 2: "memesens", 3: "sensinverse", 4: "chauss", 5: "droite", 6: "engageait", 8: "stationnement",
              9: "quitt", 10: "prenai", 11: "recul", 12: "doubl", 13: "irregul", 14: "changeai", 17: "parking",
              18: "sortai", 19: "empiet", 20: "interdit", 21: "priorit", 22: "demi", 23: "portiere"}


def _n(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", t)


def _latin(t: str) -> bool:
    return len(re.findall(r"[A-Za-z0-9]", t or "")) >= 2


def _clean_name(v: str) -> str:
    """'FICTIF Karim anduirey' -> 'FICTIF Karim' : drop printed-label fragments (lower-case words)."""
    toks = [t for t in re.split(r"\s+", v.strip()) if t]
    toks = [re.sub(r"\(?c?[aeo]?ndui\w*\)?$", "", t) for t in toks]  # printed '(conduite)' glued to the name
    keep = [t for t in toks if t and (t[:1].isupper() or any(c.isdigit() for c in t))]
    return " ".join(keep) or v.strip()


def _iso(s: str) -> str | None:
    m = re.search(r"(\d{1,2})\s*[/.-]\s*(\d{1,2})\s*[/.-]\s*(\d{4})", s or "")
    if not m:
        return None
    d, mo, y = (int(x) for x in m.groups())
    try:
        from datetime import date

        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def _ink_mask(rgb: np.ndarray) -> np.ndarray:
    """Pen ink (blue / violet), the colour used to fill and tick a constat."""
    import cv2

    # HSV hue 100-150 (OpenCV scale 0-180) = blue to violet. Printed text is black/grey (low
    # saturation) so it is excluded by s >= 70, and very dark or very light pixels are noise.
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    h, s, v = hsv[..., 0].astype(int), hsv[..., 1].astype(int), hsv[..., 2].astype(int)
    return (h >= 100) & (h <= 150) & (s >= 70) & (v >= 40) & (v <= 235)


def _content_bbox(rgb: np.ndarray) -> tuple[int, int]:
    """Left/right x of the printed form (ignores white margins)."""
    g = rgb.mean(axis=2)
    cols = np.where((g < 200).mean(axis=0) > 0.05)[0]
    if len(cols) < 10:
        return 0, rgb.shape[1] - 1
    return int(cols[0]), int(cols[-1])


def _overlaps(b: tuple[int, int, int, int], lines: list[Line]) -> bool:
    x1, y1, x2, y2 = b
    for ln in lines:
        if len(ln.text) >= 3 and x1 < ln.x2 and x2 > ln.x and y1 < ln.y + ln.h and y2 > ln.y:
            return True
    return False


def _case_rows(lines: list[Line], W: int) -> dict[int, float]:
    """y centre of each circumstance row 1..23 (monotone fit + interpolation)."""
    cands = []
    for ln in lines:
        if not (0.25 * W < ln.x < 0.55 * W):
            continue
        m = re.match(r"\s*(\d{1,2})\s*\D", ln.text + " ")
        t = _n(ln.text)
        n = int(m.group(1)) if m and 1 <= int(m.group(1)) <= 23 else None
        if n is None:
            n = next((k for k, w in CASE_WORDS.items() if w in t), None)
        if n:
            cands.append((ln.cy, n, ln.x))
    cands.sort()
    # Rows go 1..23 from top to bottom. Taking the longest subsequence whose numbers increase
    # with y throws away OCR misreads ("8" read as "3" in the middle of the list) without any
    # threshold to tune. Missing rows are then interpolated between their neighbours.
    # longest strictly increasing subsequence on n (OCR misreads break monotony)
    best: list[list[tuple]] = []
    for c in cands:
        seq = [c]
        for s in best:
            if s[-1][1] < c[1] and len(s) + 1 > len(seq):
                seq = s + [c]
        best.append(seq)
    chain = max(best, key=len) if best else []
    rows = {n: y for y, n, _ in chain}
    if len(rows) < 4:
        return {}
    ks = sorted(rows)
    for n in range(1, 24):
        if n in rows:
            continue
        lo = max([k for k in ks if k < n], default=None)
        hi = min([k for k in ks if k > n], default=None)
        if lo and hi:
            rows[n] = rows[lo] + (rows[hi] - rows[lo]) * (n - lo) / (hi - lo)
        elif lo and len(ks) >= 2:
            step = (rows[ks[-1]] - rows[ks[0]]) / max(ks[-1] - ks[0], 1)
            rows[n] = rows[lo] + step * (n - lo)
        elif hi and len(ks) >= 2:
            step = (rows[ks[-1]] - rows[ks[0]]) / max(ks[-1] - ks[0], 1)
            rows[n] = rows[hi] - step * (hi - n)
    rows["_label_x"] = float(np.median([x for _, _, x in chain]))  # type: ignore[index]
    return rows


def _checked_boxes(rgb: np.ndarray, lines: list[Line], rows: dict) -> tuple[dict[str, list[int]], dict]:
    import cv2

    H, W = rgb.shape[:2]
    lx = rows.pop("_label_x")
    xl, xr = _content_bbox(rgb)
    ink = _ink_mask(rgb).astype(np.uint8)
    n, lab, stats, cent = cv2.connectedComponentsWithStats(ink, 8)
    ys = sorted(rows.values())
    pitch = float(np.median(np.diff(ys))) if len(ys) > 2 else 0.02 * H
    # Vehicle A boxes are a narrow column just left of the circumstance labels; the form is
    # symmetric, so the B column is the A column mirrored around the centre of the printed area.
    a_strip = (lx - 0.07 * W, lx - 0.002 * W)
    b_strip = (xl + xr - a_strip[1], xl + xr - a_strip[0])
    out: dict[str, list[int]] = {"A": [], "B": []}
    marks = []
    last = max(rows.values())
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        # A pen cross is roughly square and about one row high: this rejects dots, long
        # underlines and handwriting that spans several rows.
        if area < 15 or h < 0.35 * pitch or h > 2.5 * pitch or w > 2.5 * pitch or not 0.4 < w / max(h, 1) < 2.5:
            continue
        cx, cy = x + w / 2, y + h / 2
        side = "A" if a_strip[0] <= cx <= a_strip[1] else ("B" if b_strip[0] <= cx <= b_strip[1] else None)
        if side is None or _overlaps((x, y, x + w, y + h), lines):
            continue
        if cy > last + 0.4 * pitch:  # below the last row: the hand-written box COUNT, not a cross
            marks.append({"side": side, "box": None, "x": int(cx), "y": int(cy), "kind": "count_digit"})
            continue
        k, yk = min(rows.items(), key=lambda kv: abs(kv[1] - cy))
        if abs(yk - cy) <= 0.6 * pitch:
            out[side].append(int(k))
            marks.append({"side": side, "box": int(k), "x": int(cx), "y": int(cy)})
    return {s: sorted(set(v)) for s, v in out.items()}, {"marks": marks, "strips": {"A": a_strip, "B": b_strip},
                                                          "row_pitch": round(pitch, 1)}


def _signatures(rgb: np.ndarray, lines: list[Line], y_min: float) -> dict[str, str | None]:
    H, W = rgb.shape[:2]
    lab = next((ln for ln in lines if ln.cy > y_min and re.search(r"signat|conduct|onduot", _n(ln.text))), None)
    if lab is None:
        return {"A": None, "B": None}
    y1, y2 = int(max(0, lab.y - 0.035 * H)), int(min(H, lab.y + lab.h + 0.03 * H))
    ink = _ink_mask(rgb[y1:y2])
    res = {}
    for side, (a, b) in (("A", (0, W // 2)), ("B", (W // 2, W))):
        res[side] = "presente" if int(ink[:, a:b].sum()) >= max(60, int(0.00004 * H * W)) else "absente"
    return res


def read_constat(rgb: np.ndarray, lines: list[Line]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return ({field: (value, page_position)}, debug)."""
    H, W = rgb.shape[:2]
    out: dict[str, Any] = {}
    pos: dict[str, Any] = {}

    def put(k, v, ln=None):
        if v not in (None, "", []):
            out[k] = v
            if ln is not None:
                pos[k] = [round(ln.x), round(ln.y)]

    # --- header: date, heure, lieu
    top = [ln for ln in lines if ln.cy < 0.25 * H]
    for ln in top:
        t = _n(ln.text)
        if "date" in t or "accident" in t:
            d = _iso(ln.text)
            if d:
                put("date_accident", d, ln)
                break
    if "date_accident" not in out:
        for ln in top:
            if _iso(ln.text):
                put("date_accident", _iso(ln.text), ln)
                break
    for ln in top:
        m = re.search(r"\b(\d{1,2})\s*[hH:]\s*(\d{2})\b", ln.text)
        if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
            put("heure_accident", f"{int(m.group(1)):02d}:{m.group(2)}", ln)
            break
    lieu = next((ln for ln in top if "lieu" in _n(ln.text)), None)
    if lieu:
        rest = re.sub(r"(?i)^.*?lieu\s*pr.?cis\s*[:.]?", "", lieu.text).strip(" :.")
        if len(rest) >= 4:
            put("lieu", rest, lieu)
        else:
            same = [ln for ln in top if ln is not lieu and abs(ln.cy - lieu.cy) < 0.015 * H and ln.x > lieu.x2 - 5
                    and _latin(ln.text)]
            if same:
                ln = min(same, key=lambda l: l.x)
                put("lieu", ln.text.strip(), ln)

    # --- vehicle columns
    rows = _case_rows(lines, W)
    lx = rows.get("_label_x", 0.33 * W)
    xl, xr = _content_bbox(rgb)
    anchors = []
    glued: list[tuple[str, str, Line]] = []
    for ln in lines:
        if ln.x > 0.1 * W or ln.cy < 0.2 * H:
            continue
        t = _n(ln.text)
        if "atte" in t or "attest" in t:
            continue
        for field, rx in ANCHORS:
            if re.search(rx, t):
                anchors.append((field, ln))
                # label and value read as one box: 'Conducteur FICTIF Karim'
                m = re.match(r"(?i)\s*(conducteur|marque\s*type|marque)\s+(.{3,})$", ln.text)
                if m and ln.x2 <= lx + 0.01 * W:
                    glued.append((f"{field}_A", m.group(2), ln))
                break
    win = 0.021 * H
    cand: dict[str, list[tuple[float, Line]]] = {}
    for ln in lines:
        if not _latin(ln.text) or ln.cy < 0.2 * H:
            continue
        if 0.09 * W <= ln.x and ln.x2 <= lx + 0.01 * W:
            side = "A"
        elif ln.x >= xl + xr - lx + 0.015 * W:
            side = "B"
        else:
            continue
        if not anchors:
            break
        field, a = min(anchors, key=lambda fa: abs(fa[1].cy - ln.cy))
        dy = abs(a.cy - ln.cy)
        needs_digit = field in ("immatriculation", "numero_police", "numero_permis")
        if dy <= win and (not needs_digit or re.search(r"\d", ln.text)):
            cand.setdefault(f"{field}_{side}", []).append((dy, ln))
    for key, v, ln in glued:
        if key not in cand:
            cand[key] = [(0.0, Line(ln.x, ln.y, ln.w, ln.h, v, ln.conf))]
    for key, lst in cand.items():
        dy, ln = min(lst, key=lambda t: t[0])
        v = ln.text.strip()
        if key.startswith(("conducteur_nom", "assure_nom")):
            v = _clean_name(v)
        put(key, v, ln)

    # --- damage zone ("point de choc" / "degats apparents") written above / below its label
    pc = next((ln for ln in lines if re.search(r"pointde.?choc|pointdechoc", _n(ln.text))), None)
    ob = next((ln for ln in lines if "observation" in _n(ln.text)), None)
    dmg: dict[str, list[Line]] = {}
    if pc is not None:
        y_end = ob.y if ob is not None else pc.y + 0.18 * H
        for ln in lines:
            if not (pc.y + pc.h <= ln.cy <= y_end) or not _latin(ln.text):
                continue
            t = _n(ln.text)
            if re.search(r"degat|apparent|indiquer|observ|croquis|nombre|croix", t) or len(ln.text) < 4:
                continue
            if re.match(r"\s*\d{1,2}\s*[A-Za-z]", ln.text):  # a circumstance label (e.g. '22 faisait un demi tour')
                continue
            side = "A" if ln.x2 <= lx + 0.02 * W else ("B" if ln.x >= xl + xr - lx - 0.02 * W else None)
            if side:
                dmg.setdefault(side, []).append(ln)
        for side, lst in dmg.items():
            ln = max(lst, key=lambda l: len(re.findall(r"[A-Za-z]", l.text)))
            put(f"degats_apparents_{side}", ln.text.strip(" ,."), ln)

    # --- circumstance boxes + signatures
    debug: dict[str, Any] = {"anchors": {f: [round(a.x), round(a.y)] for f, a in anchors}, "positions": pos}
    if rows:
        boxes, dbg = _checked_boxes(rgb, lines, dict(rows))
        debug["boxes"] = dbg
        out["cases_A"], out["cases_B"] = boxes["A"], boxes["B"]
        sig = _signatures(rgb, lines, max(v for k, v in rows.items() if k != "_label_x"))
    else:
        sig = _signatures(rgb, lines, 0.6 * H)
    for s in ("A", "B"):
        if sig.get(s):
            out[f"signature_{s}"] = sig[s]
    return out, debug
