"""Agent évaluateur de dommages — analyse des images du dossier.

Voie A (illustrations synthétiques) : détection des marqueurs rouges
(OpenCV HSV) → zone, étendue, gravité indicative.
Voie B (photographies) : classifieur entraîné (features CV + HOG,
backend/ml) → type de dommage + gravité. Si VehiDE est présent sous
data/vehide/, le modèle est entraîné dessus ; sinon, un modèle de secours
entraîné sur images synthétiques générées est utilisé — la limite est
documentée et journalisée.

Chaque image produit une preuve `ev-image-*` ; la comparaison déclarées /
observées est faite par l'auditeur de cohérence.
"""
from __future__ import annotations

import io
import time
from typing import Any

import numpy as np

from app.ml.damage_model import predict_damage
from app.pipeline.context import ClaimContext, DocumentInfo
from app.pipeline.errors import ErrorState, PipelineError
from app.schemas.evidence_store import EvidenceItem

SEVERITY_FROM_RATIO = [(0.004, "light"), (0.03, "moderate"), (float("inf"), "severe")]


def render_svg(path: str) -> np.ndarray:
    """Rendu d'une illustration SVG en image OpenCV.

    Voie primaire : svglib + reportlab/renderPM (nécessite rlPyCairo).
    Voie de repli : PyMuPDF (MuPDF natif) — utilisée quand rlPyCairo/pycairo
    est absent (ex. déploiement cloud sans roue Linux pour pycairo). Les deux
    voies produisent un PNG rasterisé, l'analyse OpenCV est invariante à
    l'échelle (proportions HSV).
    """
    import cv2

    png_bytes: bytes | None = None
    try:
        from reportlab.graphics import renderPM
        from svglib.svglib import svg2rlg

        drawing = svg2rlg(path)
        png_bytes = renderPM.drawToString(drawing, fmt="PNG")
    except Exception:
        png_bytes = None  # rlPyCairo absent ou SVG non supporté → repli MuPDF
    if png_bytes is None:
        import fitz

        doc = fitz.open(path)
        try:
            pix = doc[0].get_pixmap(dpi=120)
            png_bytes = pix.tobytes("png")
        finally:
            doc.close()
    arr = np.frombuffer(png_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise PipelineError(
            ErrorState.LOW_QUALITY,
            f"Illustration SVG non rendable : {path}",
        )
    return img


def _severity_from_ratio(ratio: float) -> str:
    for threshold, level in SEVERITY_FROM_RATIO:
        if ratio <= threshold:
            return level
    return "severe"


def analyze_image_document(doc: DocumentInfo) -> dict[str, Any]:
    """Analyse une image (SVG rendu ou photo) et retourne les constats."""
    import cv2

    if doc.doc_type == "image" and doc.path.suffix.lower() == ".svg":
        img = render_svg(str(doc.path))
        method = "svg-render+red-marker"
    else:
        img = cv2.imread(str(doc.path), cv2.IMREAD_COLOR)
        if img is None:
            from PIL import Image

            try:
                pil = Image.open(doc.path).convert("RGB")
                img = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
            except Exception as exc:
                raise PipelineError(
                    ErrorState.LOW_QUALITY,
                    f"Image illisible : {doc.filename} ({exc})",
                    {"doc_id": doc.doc_id},
                ) from exc
        method = "photo"

    from app.ml.damage_features import looks_like_diagram, red_marker_analysis

    marker = red_marker_analysis(img)
    is_diagram = method.startswith("svg-render") or looks_like_diagram(img)
    result: dict[str, Any] = {
        "doc_id": doc.doc_id,
        "filename": doc.filename,
        "method": method,
        "width": int(img.shape[1]),
        "height": int(img.shape[0]),
        "sharpness": float(cv2.Laplacian(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()),
    }

    if is_diagram:
        # Illustration vectorielle : l'absence OU la présence de marqueur
        # rouge est une conclusion fiable (chemin synthetic-marker).
        detected = bool(marker["has_marker"])
        ratio = float(marker["red_ratio"])
        severity = _severity_from_ratio(ratio) if detected else "none"
        result.update({
            "damage_detected": detected,
            "analysis_path": "synthetic-marker",
            "zone_label": marker.get("zone_label") if detected else None,
            "bbox": marker.get("bbox") if detected else None,
            "damage_extent_ratio": round(ratio, 5),
            "severity": severity,
            "severity_basis": "zone-marquée (aire relative de la zone annotée)",
            "confidence": 0.85 if not detected else min(0.92, 0.75 + ratio * 5),
        })
    else:
        prediction = predict_damage(img)
        if prediction:
            result.update({
                "damage_detected": prediction["damage_type"] != "none",
                "analysis_path": "trained-classifier",
                "damage_type": prediction["damage_type"],
                "severity": prediction["severity"],
                "damage_type_confidence": round(prediction["damage_type_confidence"], 3),
                "severity_confidence": round(prediction["severity_confidence"], 3),
                "probabilities": prediction["probabilities"],
                "model": predict_meta(),
                "confidence": round(
                    0.5 * prediction["damage_type_confidence"]
                    + 0.5 * prediction["severity_confidence"], 3
                ),
            })
        else:
            # Pas de modèle disponible : heuristique prudente et documentée.
            blur = result["sharpness"] < 25
            result.update({
                "damage_detected": False,
                "analysis_path": "heuristic-fallback",
                "severity": "unknown",
                "confidence": 0.3,
                "limitation": (
                    "Classifieur entraîné indisponible : aucune détection fiable "
                    "sur photographie. Aucune conclusion de dommage n'est émise."
                ),
                "image_quality": "low" if blur else "acceptable",
            })
            if blur:
                result["quality_flag"] = "low_quality"
    return result


def predict_meta() -> dict[str, Any]:
    from app.ml.damage_model import damage_model_info

    info = damage_model_info()
    return {
        "trained_on": info.get("dataset", "inconnu"),
        "val_accuracy_type": info.get("accuracy_type"),
        "val_accuracy_severity": info.get("accuracy_severity"),
    }


def process_images(ctx: ClaimContext) -> None:
    """Analyse toutes les images du dossier et écrit les preuves."""
    started = time.perf_counter()
    index = 0
    for doc in ctx.documents:
        if doc.doc_type != "image":
            continue
        try:
            finding = analyze_image_document(doc)
        except PipelineError as exc:
            doc.status = "unreadable"
            ctx.log("image_unreadable", level="error", doc_id=doc.doc_id,
                    state=exc.state.value, message=exc.message)
            continue
        doc.status = "ok"
        doc.analysis.update({"image_analysis": finding})
        ctx.damage_findings.append(finding)

        detected = finding.get("damage_detected", False)
        severity = finding.get("severity", "unknown")
        zone = finding.get("zone_label") or "zone non localisée"
        if detected:
            claim_text = (
                f"L'image « {doc.filename} » montre un dommage ({severity}) "
                f"localisé : {zone}."
            )
        else:
            claim_text = (
                f"L'image « {doc.filename} » ne montre pas de dommage notable "
                f"(méthode : {finding.get('analysis_path', 'n/a')})."
            )
        attributes: dict[str, Any] = {
            "zone": zone,
            "severity": severity,
            "detected": detected,
            "analysis_path": finding.get("analysis_path"),
            "doc_id": doc.doc_id,
            "bbox": finding.get("bbox"),
        }
        if finding.get("damage_type"):
            attributes["damage_type"] = finding["damage_type"]
        ctx.store.add_evidence(
            EvidenceItem(
                evidence_id=f"ev-image-{index:02d}-{doc.doc_id[:24].lower()}",
                source_type="image",
                source_ref=f"{doc.filename}#analyse-vision",
                claim=claim_text,
                confidence=float(finding.get("confidence", 0.5)),
                attributes=attributes,
            )
        )
        index += 1

    ctx.timing("image_agent", (time.perf_counter() - started) * 1000)
    ctx.log("images_analyzed", count=index)
