"""S4c - Image agent.

Reads ONE kind of input: the photos attached to the claim. Returns ``list[Evidence]``.
It never decides coverage and never reads another agent's output.

Two backends behind one ``run``:

1. **SVG heuristic** (no ML). Covers the synthetic reference images. The file is parsed with
   ``xml.etree`` and we look for the red damage overlay (``fill="#dc4b4b"``), the explicit
   "sans dommage" / "aucun dommage" wording, the ``Zone a analyser :`` line and the view
   (side / front / rear, from the file name first, then the title).
2. **Raster detector** (``.png`` / ``.jpg``): a Faster R-CNN trained with
   ``scripts/train_vehide.py``. ``torch`` is imported lazily inside ``_load_model`` so the rest of
   the project runs without it. If the weights or torch are missing (or inference fails) the agent
   emits a LOW-confidence "unverified" fact (confidence <= 0.4, ``damage=None``) so the pipeline
   routes the claim to a human instead of guessing.

Evidence ids (``<slug>`` comes from the file name, ``damage-left-side.svg`` -> ``left-side``)::

    ev-image-<slug>-damage            {"damage": True, "zone", "view", "area_ratio", "severity", "method"}
    ev-image-<slug>-clear             {"damage": False, ...}
    ev-image-<slug>-unverified        {"damage": None, "low_quality": True, ...}   (cannot tell)
    ev-image-<slug>-missing           {"missing": True, "reason", "low_quality": bool}
    ev-image-<slug>-integrity-issue   {"integrity_issue": True, "kind": "prompt_injection", ...}

Decisions worth knowing (they differ slightly from the literal wording of the Step 4 prompt):

* An SVG with NO red overlay AND NO explicit "no damage" statement is **unverified**, not damage:
  silence is not evidence of damage, and a made-up "damage" fact would feed the fraud signals.
* An SVG with BOTH a red overlay and a "no damage" statement is a conflict: reported as damage
  with confidence 0.5 and ``conflict=True`` so it goes to a human.
* No image attached -> no evidence at all (photos are optional; case CLM-SYN-004 has none).
* A bad file never crashes the agent: it becomes ``-missing`` with ``low_quality=True``.
  ``ExtractionError`` is reserved for an I/O error on a file that exists.
* The raster detector knows WHETHER and WHAT damage is visible, not WHICH door: ``zone`` is None.
* SVG text is untrusted data too: instruction-like text is flagged and the zone is dropped.
"""

from __future__ import annotations

import functools
import importlib.util
import io
import json
import math
import os
import re
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from vericlaim.agents.document_agent import detect_injection  # pure text helper, no agent output read
from vericlaim.schemas import Attachment, Claim, Evidence, ExtractionError

__all__ = ["run", "_detect_with_model"]

IMAGE_EXTENSIONS = {".svg", ".png", ".jpg", ".jpeg"}
MAX_BYTES = 20_000_000

SVG_DAMAGE_FILL = "#dc4b4b"
CONF_SVG = 0.90
CONF_SVG_CONFLICT = 0.50
CONF_UNVERIFIED = 0.30  # must stay <= 0.4 (S4c)
MODEL_CONF_CAP = 0.85  # a detector is never as certain as a structured form (S4c)
CLEAR_CONF = 0.60  # "the detector saw nothing": weaker than a positive detection
DEFAULT_SCORE_THRESHOLD = 0.50  # overridden by classes.json["score_threshold"] chosen on the dev split

#: severity from the share of the picture covered by the damage region (heuristic, not measured).
SEVERITY_MINOR_BELOW = 0.005
SEVERITY_MODERATE_BELOW = 0.05

MODEL_FILE = "vehide_best.pt"
CLASSES_FILE = "classes.json"

# --------------------------------------------------------------------------- text helpers


def _fold(text: str) -> str:
    """Lowercase, accent-free, single-spaced."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return " ".join(text.split())


def _safe_name(name: str) -> str:
    """File name that is safe inside ``source_ref`` (a pointer, never a path)."""
    name = "".join(c for c in name if ord(c) >= 32).replace("\\", "/").rsplit("/", 1)[-1]
    name = name.lstrip("/~\\ ").replace("#", "_")
    return name[:100] or "image"


def _slug(att: Attachment) -> str:
    stem = Path(att.path.replace("\\", "/")).stem
    s = re.sub(r"[^a-z0-9]+", "-", _fold(stem)).strip("-")
    if s.startswith("damage-"):
        s = s[len("damage-"):]
    return s[:60].strip("-") or "image"


_VIEW_PATTERNS = (
    ("rear", re.compile(r"\b(rear|back|arriere)\b")),
    ("front", re.compile(r"\b(front|face)\b|\bvue avant\b")),
    ("side", re.compile(r"\b(side|lateral|left|right|gauche|droite|cote)\b")),
)


def _view_from(text: str) -> str | None:
    folded = _fold(re.sub(r"[-_.]+", " ", text))
    for view, rx in _VIEW_PATTERNS:
        if rx.search(folded):
            return view
    return None


def _severity(ratio: float | None) -> str | None:
    if ratio is None:
        return None
    if ratio <= 0:
        return "none"
    if ratio < SEVERITY_MINOR_BELOW:
        return "minor"
    if ratio < SEVERITY_MODERATE_BELOW:
        return "moderate"
    return "major"


# --------------------------------------------------------------------------- geometry

_NUM = re.compile(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_PATH_TOKEN = re.compile(r"([MmLlHhVvZzCcSsQqTtAa])|(-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)")
_ARITY = {"M": 2, "L": 2, "T": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "A": 7}


def _polygon_area(points: list[tuple[float, float]]) -> float:
    """Shoelace formula, absolute value."""
    if len(points) < 3:
        return 0.0
    total = 0.0
    for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
        total += x1 * y2 - x2 * y1
    return abs(total) / 2.0


def _path_points(d: str) -> list[tuple[float, float]]:
    """Vertices of an SVG path. Curves are approximated by their end points (chord polygon)."""
    items = [cmd or num for cmd, num in _PATH_TOKEN.findall(d or "")]
    pts: list[tuple[float, float]] = []
    cx = cy = sx = sy = 0.0
    cmd: str | None = None
    i = 0
    while i < len(items):
        tok = items[i]
        if tok.isalpha():
            cmd = tok
            i += 1
            if cmd in "Zz":
                cx, cy = sx, sy
            continue
        if cmd is None or cmd in "Zz":
            break
        upper, rel = cmd.upper(), cmd.islower()
        n = _ARITY[upper]
        args = items[i:i + n]
        if len(args) < n or any(a.isalpha() for a in args):
            break
        vals = [float(a) for a in args]
        i += n
        if upper == "H":
            cx = vals[0] + (cx if rel else 0.0)
        elif upper == "V":
            cy = vals[0] + (cy if rel else 0.0)
        else:
            ex, ey = {"C": vals[4:6], "S": vals[2:4], "Q": vals[2:4], "A": vals[5:7]}.get(upper, vals[0:2])
            cx, cy = (cx + ex, cy + ey) if rel else (ex, ey)
        pts.append((cx, cy))
        if upper == "M":
            sx, sy = cx, cy
            cmd = "l" if rel else "L"  # extra pairs after a moveto are linetos
    return pts


def _fnum(el: ET.Element, attr: str, default: float = 0.0) -> float:
    m = _NUM.match((el.get(attr) or "").strip())
    return float(m.group(0)) if m else default


def _shape_area(el: ET.Element, tag: str) -> float:
    """Area of one SVG shape in user units. Ignores transforms and overlaps (documented limit)."""
    if tag == "rect":
        return max(_fnum(el, "width"), 0.0) * max(_fnum(el, "height"), 0.0)
    if tag == "circle":
        return math.pi * _fnum(el, "r") ** 2
    if tag == "ellipse":
        return math.pi * _fnum(el, "rx") * _fnum(el, "ry")
    if tag == "polygon":
        nums = [float(n) for n in _NUM.findall(el.get("points") or "")]
        return _polygon_area(list(zip(nums[0::2], nums[1::2])))
    if tag == "path":
        return _polygon_area(_path_points(el.get("d") or ""))
    return 0.0


# --------------------------------------------------------------------------- SVG backend


def _local(tag: Any) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _fill_of(el: ET.Element) -> str:
    fill = el.get("fill")
    if not fill:
        m = re.search(r"(?:^|;)\s*fill\s*:\s*([^;]+)", el.get("style") or "")
        fill = m.group(1) if m else ""
    return fill.strip().lower()


def _viewbox_area(root: ET.Element) -> float | None:
    vb = [float(n) for n in _NUM.findall(root.get("viewBox") or "")]
    if len(vb) == 4 and vb[2] > 0 and vb[3] > 0:
        return vb[2] * vb[3]
    w, h = _fnum(root, "width"), _fnum(root, "height")
    return w * h if w > 0 and h > 0 else None


_SAFE_ZONE = re.compile(r"[a-z0-9][a-z0-9 ,;'/()\-.]{0,119}")  # alnum first: never looks like a path
_ZONE_LINE = re.compile(r"zone\s+a\s+analyser\s*:\s*(.+)")


def _zone_from(texts: list[str]) -> tuple[str, list[str]] | None:
    for text in texts:
        m = _ZONE_LINE.search(_fold(text))
        if not m:
            continue
        zone = m.group(1).strip().rstrip(".")
        if not _SAFE_ZONE.fullmatch(zone) or detect_injection(zone):
            return None
        return zone, [z for z in re.split(r"\s*(?:,|;|/|\bet\b)\s*", zone) if z]
    return None


def _parse_svg(raw: bytes) -> ET.Element:
    """Parse untrusted SVG bytes. DOCTYPE/ENTITY is refused (entity-expansion attacks)."""
    if re.search(rb"<!\s*(doctype|entity)", raw, re.IGNORECASE):
        raise ValueError("doctype/entity declarations are not allowed")
    return ET.fromstring(raw)


def _analyse_svg(raw: bytes, name: str, slug: str) -> list[Evidence]:
    try:
        root = _parse_svg(raw)
    except (ET.ParseError, ValueError, RecursionError):
        return [_missing(slug, name, "unreadable", low_quality=True)]
    if _local(root.tag) != "svg":
        return [_missing(slug, name, "not_an_svg", low_quality=True)]

    texts: list[str] = []
    red_area = 0.0
    red_count = 0
    for el in root.iter():
        tag = _local(el.tag)
        if tag in {"title", "desc", "text", "tspan"}:
            texts.append("".join(el.itertext()))
        if _fill_of(el) == SVG_DAMAGE_FILL:
            red_count += 1
            red_area += _shape_area(el, tag)
    total = _viewbox_area(root)
    ratio = round(min(red_area / total, 1.0), 4) if total else None

    all_text = " ".join(texts)
    injection = detect_injection(all_text)
    no_damage_text = bool(re.search(r"\b(?:sans|aucun)\s+dommage", _fold(all_text)))
    view = _view_from(name) or _view_from(" ".join(texts[:1])) or _view_from(all_text) or "unknown"
    zone = None if injection else _zone_from(texts)
    zone_text, zones = zone if zone else (None, [])

    conflict = bool(red_count and no_damage_text)
    if red_count:
        damage: bool | None = True
        conf = CONF_SVG_CONFLICT if conflict else CONF_SVG
    elif no_damage_text:
        damage, conf = False, CONF_SVG
    else:
        damage, conf = None, CONF_UNVERIFIED

    ref = f"{name}#svg"
    attrs: dict[str, Any] = {
        "damage": damage,
        "zone": zone_text,
        "zones": zones,
        "view": view,
        "area_ratio": ratio if damage else (0.0 if damage is False else None),
        "severity": _severity(ratio) if damage else ("none" if damage is False else None),
        "method": "svg-geometry",
    }
    if conflict:
        attrs["conflict"] = True
    where = {"side": "vue laterale", "front": "vue avant", "rear": "vue arriere"}.get(view, "vue non determinee")
    out: list[Evidence]
    if damage is True:
        zone_part = f" : {zone_text}" if zone_text else ""
        note = " (indications contradictoires dans le fichier)" if conflict else ""
        out = [Evidence(
            evidence_id=f"ev-image-{slug}-damage", source_type="image", source_ref=ref,
            claim=f"L'image {name} ({where}) montre une zone endommagee{zone_part}{note}.",
            confidence=conf, attributes=attrs)]
    elif damage is False:
        out = [Evidence(
            evidence_id=f"ev-image-{slug}-clear", source_type="image", source_ref=ref,
            claim=f"L'image {name} ({where}) ne montre aucun dommage notable.",
            confidence=conf, attributes=attrs)]
    else:
        attrs["low_quality"] = True
        out = [Evidence(
            evidence_id=f"ev-image-{slug}-unverified", source_type="image", source_ref=ref,
            claim=f"L'image {name} ne permet pas de conclure a la presence ou a l'absence de dommage.",
            confidence=conf, attributes=attrs)]
    if injection:
        out.append(_integrity(slug, name, injection))
    return out


# --------------------------------------------------------------------------- shared evidence builders


def _missing(slug: str, name: str, reason: str, *, low_quality: bool) -> Evidence:
    if reason == "file_not_found":
        sentence = f"L'image {name} referencee dans le dossier est introuvable."
    else:
        sentence = f"L'image {name} est illisible ou inexploitable (raison : {reason})."
    return Evidence(
        evidence_id=f"ev-image-{slug}-missing", source_type="image", source_ref=name, claim=sentence,
        confidence=1.0, attributes={"missing": True, "reason": reason, "low_quality": low_quality})


def _integrity(slug: str, name: str, patterns: list[str]) -> Evidence:
    return Evidence(
        evidence_id=f"ev-image-{slug}-integrity-issue", source_type="image", source_ref=f"{name}#integrity",
        claim=("L'image jointe contient un texte qui ressemble a une instruction adressee au systeme de "
               "traitement ; ce texte n'a pas ete transmis et le dossier doit etre verifie par un gestionnaire."),
        confidence=1.0,
        attributes={"integrity_issue": True, "kind": "prompt_injection", "patterns": patterns,
                    "text_forwarded": False})


# --------------------------------------------------------------------------- raster backend


def _models_dir() -> Path:
    env = os.environ.get("VERICLAIM_MODELS_DIR")
    return Path(env) if env else Path(__file__).resolve().parents[2] / "models"


def _model_available() -> bool:
    """True when weights + classes file exist AND torch/torchvision are installed (nothing imported)."""
    d = _models_dir()
    if not ((d / MODEL_FILE).is_file() and (d / CLASSES_FILE).is_file()):
        return False
    return importlib.util.find_spec("torch") is not None and importlib.util.find_spec("torchvision") is not None


def _sniff_format(raw: bytes) -> str | None:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    return None


def _decodes(raw: bytes) -> bool:
    """Header-level validation with Pillow when available (Pillow ships with matplotlib)."""
    try:
        from PIL import Image
    except ImportError:  # pragma: no cover
        return True
    try:
        with Image.open(io.BytesIO(raw)) as img:
            img.verify()
        return True
    except Exception:  # untrusted bytes in a third-party decoder: any failure = unreadable
        return False


@functools.lru_cache(maxsize=1)
def _load_model(weights: str, classes_file: str, mtime: float):
    """Load the Faster R-CNN once. ``mtime`` only invalidates the cache when the file changes."""
    import torch  # lazy: the project must run without torch
    from torchvision.models.detection import fasterrcnn_resnet50_fpn_v2

    ckpt = torch.load(weights, map_location="cpu", weights_only=True)
    n = int(ckpt["num_classes"])
    model = fasterrcnn_resnet50_fpn_v2(
        weights=None, weights_backbone=None, num_classes=n + 1,
        min_size=int(ckpt.get("min_size", 800)), max_size=int(ckpt.get("max_size", 1333)))
    res = model.load_state_dict(ckpt["model"], strict=False)
    # Training used frozen BatchNorm (no num_batches_tracked buffers); eval-mode BN is equivalent.
    bad = [k for k in res.missing_keys if not k.endswith("num_batches_tracked")]
    if bad or res.unexpected_keys:
        raise RuntimeError(f"checkpoint does not match the model: missing={bad[:3]} unexpected={res.unexpected_keys[:3]}")
    model.eval()
    meta = json.loads(Path(classes_file).read_text(encoding="utf-8"))
    classes = meta if isinstance(meta, list) else list(meta["classes"])
    threshold = DEFAULT_SCORE_THRESHOLD if isinstance(meta, list) else float(meta.get("score_threshold", DEFAULT_SCORE_THRESHOLD))
    if len(classes) != n:
        raise RuntimeError(f"classes.json has {len(classes)} classes but the checkpoint has {n}")
    return model, classes, threshold


def _detect_with_model(path: Path) -> dict[str, Any]:
    """Run the trained detector on one raster image.

    Returns ``{"damage": bool, "classes": [...], "area_ratio": float, "max_score": float}`` (plus
    ``score_threshold``). Raises if torch / weights are unavailable: ``run`` catches that and falls back.
    """
    import torch  # lazy
    from PIL import Image
    from torchvision.transforms.functional import pil_to_tensor

    d = _models_dir()
    weights, classes_file = d / MODEL_FILE, d / CLASSES_FILE
    model, classes, threshold = _load_model(str(weights), str(classes_file), weights.stat().st_mtime)

    with Image.open(path) as img:
        img = img.convert("RGB")
        width, height = img.size
        tensor = pil_to_tensor(img).float() / 255.0
    with torch.no_grad():
        out = model([tensor])[0]

    scores, boxes, labels = out["scores"], out["boxes"], out["labels"]
    keep = scores >= threshold
    found = [classes[int(lb) - 1] for lb in labels[keep] if 1 <= int(lb) <= len(classes)]
    # union area of kept boxes on a 4x down-scaled grid
    scale = 4
    mask = torch.zeros((height // scale + 1, width // scale + 1), dtype=torch.bool)
    for x0, y0, x1, y1 in (boxes[keep] / scale).round().int().tolist():
        mask[max(y0, 0):max(y1, 0), max(x0, 0):max(x1, 0)] = True
    ratio = float(mask.float().mean()) if bool(keep.any()) else 0.0
    best = float(scores[keep].max()) if bool(keep.any()) else (float(scores.max()) if len(scores) else 0.0)
    return {"damage": bool(keep.any()), "classes": sorted(set(found)), "area_ratio": round(ratio, 4),
            "max_score": round(best, 4), "score_threshold": threshold}


def _analyse_raster(raw: bytes, path: Path, name: str, slug: str) -> list[Evidence]:
    fmt = _sniff_format(raw)
    if fmt is None or not _decodes(raw):
        return [_missing(slug, name, "unreadable", low_quality=True)]
    view = _view_from(name) or "unknown"
    ref = f"{name}#image"
    model_error: str | None = None
    if _model_available():
        try:
            res = _detect_with_model(path)
        except Exception as exc:  # inference must never crash the pipeline; the type is recorded
            model_error = type(exc).__name__
        else:
            ratio = float(res["area_ratio"])
            attrs = {"damage": bool(res["damage"]), "classes": list(res["classes"]), "zone": None, "view": view,
                     "area_ratio": ratio, "severity": _severity(ratio), "max_score": res["max_score"],
                     "score_threshold": res.get("score_threshold"), "method": "faster-rcnn-vehide"}
            if res["damage"]:
                conf = min(float(res["max_score"]), MODEL_CONF_CAP)
                found = ", ".join(res["classes"]) or "dommage"
                return [Evidence(
                    evidence_id=f"ev-image-{slug}-damage", source_type="image", source_ref=ref,
                    claim=f"Le detecteur releve un dommage visible sur l'image {name} (type : {found}).",
                    confidence=conf, attributes=attrs)]
            return [Evidence(
                evidence_id=f"ev-image-{slug}-clear", source_type="image", source_ref=ref,
                claim=f"Le detecteur ne releve aucun dommage visible sur l'image {name}.",
                confidence=min(CLEAR_CONF, MODEL_CONF_CAP), attributes=attrs)]
    attrs = {"damage": None, "zone": None, "view": view, "method": "raster-no-model", "format": fmt,
             "model_available": False, "low_quality": True}
    if model_error:
        attrs["model_error"] = model_error
    return [Evidence(
        evidence_id=f"ev-image-{slug}-unverified", source_type="image", source_ref=ref,
        claim=(f"L'image {name} est lisible mais aucun detecteur n'a pu l'analyser ; "
               "la presence d'un dommage n'est pas verifiee."),
        confidence=CONF_UNVERIFIED, attributes=attrs)]


# --------------------------------------------------------------------------- entry point


def _is_image(att: Attachment) -> bool:
    return Path(att.path.replace("\\", "/")).suffix.lower() in IMAGE_EXTENSIONS or (att.type or "") == "image"


def run(claim: Claim, base_dir: Path) -> list[Evidence]:
    """Turn every image attached to ``claim`` into evidence (paths are relative to ``base_dir``)."""
    evidences: list[Evidence] = []
    used: set[str] = set()
    for att in (a for a in claim.attachments if _is_image(a)):
        slug = _slug(att)
        n = 1
        while slug in used:  # two files with the same stem must not collide on ids
            n += 1
            slug = f"{_slug(att)}-{n}"
        used.add(slug)

        name = _safe_name(att.name)
        path = Path(base_dir) / att.path  # the disk is the source of truth, not the intake flag
        if not path.is_file():
            evidences.append(_missing(slug, name, "file_not_found", low_quality=False))
            continue
        try:
            if path.stat().st_size > MAX_BYTES:
                evidences.append(_missing(slug, name, "too_large", low_quality=True))
                continue
            raw = path.read_bytes()
        except OSError as exc:
            raise ExtractionError(f"image: cannot read {name} ({type(exc).__name__})") from exc
        if not raw.strip():
            evidences.append(_missing(slug, name, "empty", low_quality=True))
        elif path.suffix.lower() == ".svg":
            evidences.extend(_analyse_svg(raw, name, slug))
        else:
            evidences.extend(_analyse_raster(raw, path, name, slug))
    return evidences