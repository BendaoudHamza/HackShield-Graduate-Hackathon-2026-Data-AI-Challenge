"""Backend déterministe pour les fixtures SVG synthétiques (hors inférence CV raster)."""

from pathlib import Path

from vericlaim.schemas.claim import IngestionError
from vericlaim.schemas.multimodal_contracts import ImageAnalysisOutput, ImageAnalysisStatus
from vericlaim.vision.svg_analyzer import analyze_svg_image


class SVGFixtureImageBackend:
    """Enveloppe analyze_svg_image sous l'interface ImageAnalysisBackend."""

    model_name: str = "vericlaim-svg-fixture-analyzer"
    model_version: str = "1.0.0"

    def supports_extension(self, extension: str) -> bool:
        return extension.lower() == ".svg"

    def analyze(self, image_path: Path, *, source_ref: str) -> ImageAnalysisOutput:
        try:
            raw = analyze_svg_image(image_path, source_ref=source_ref)
        except (IngestionError, OSError) as exc:
            return ImageAnalysisOutput(
                source_ref=source_ref,
                detected_damage=None,
                vehicle_zone="zone non identifiee",
                severity="unknown",
                confidence=0.0,
                bounding_boxes=[],
                status="failed",
                is_synthetic_fixture=True,
                model_name=self.model_name,
                model_version=self.model_version,
                summary=f"Échec de lecture de l'image SVG {source_ref}.",
                error_message=str(exc),
                extraction_metadata={"image_format": "svg"},
            )

        status: ImageAnalysisStatus
        damage_type: str | None = None
        if raw.damage_detected is True:
            status = "analyzed"
            damage_type = "bodywork_damage"
        elif raw.damage_detected is False:
            status = "no_damage_detected"
        else:
            status = "uncertain"

        return ImageAnalysisOutput(
            source_ref=raw.source_ref,
            detected_damage=raw.damage_detected,
            damage_type=damage_type,
            vehicle_zone=raw.zone,
            severity=raw.severity,
            confidence=raw.confidence,
            bounding_boxes=[],
            status=status,
            is_synthetic_fixture=True,
            model_name=self.model_name,
            model_version=self.model_version,
            summary=raw.summary,
            warnings=[],
            extraction_metadata={
                "image_format": raw.image_format,
                "visual_cues": list(raw.visual_cues),
            },
        )
