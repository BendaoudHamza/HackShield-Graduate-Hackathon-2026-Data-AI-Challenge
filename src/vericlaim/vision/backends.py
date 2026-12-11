"""Vision backends (owner: AI). A backend turns a photo path into a VisionResult.

ModelVision : trained model (what runs in production)
OracleVision: ground-truth VehiDE annotations (upper bound, used only for the stage-wise error analysis)
None        : no backend -> raster photos give a low_quality evidence and the claim goes to human review
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .features import get_embedder
from .model import VisionModel
from .via import ImageAnno, SeverityBins

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MODEL = ROOT / "models" / "vision.json"


@dataclass
class VisionResult:
    severity: str
    damage_pct: float
    confidence: float
    classes: list[str] = field(default_factory=list)
    backend: str = ""


class ModelVision:
    def __init__(self, model: VisionModel | Path | str):
        self.model = model if isinstance(model, VisionModel) else VisionModel.load(Path(model))
        self.embedder = get_embedder(self.model.embedder_name)
        self.name = f"model:{self.model.version}/{self.model.embedder_name}"

    def predict(self, path: Path) -> VisionResult:
        out = self.model.predict_features(self.embedder.embed(path)[None, :])
        probs = out["type_proba"][0] if out["type_proba"].shape[1] else []
        classes = [c for c, p in zip(self.model.class_names, probs) if p >= 0.5]
        return VisionResult(severity=out["severity"][0], damage_pct=round(float(out["fraction"][0]) * 100, 2),
                            confidence=round(float(out["confidence"][0]), 3), classes=classes, backend=self.name)


class OracleVision:
    """Ground truth from annotations: table = {filename: {"severity", "damage_pct", "classes"}}."""

    def __init__(self, table: dict[str, dict]):
        self.table, self.name = table, "oracle:ground-truth-annotations"

    @classmethod
    def from_annos(cls, annos: list[ImageAnno], bins: SeverityBins) -> "OracleVision":
        return cls({a.filename: {"severity": bins.label(a.damage_fraction), "damage_pct": round(a.damage_fraction * 100, 2),
                                 "classes": sorted(a.classes)} for a in annos})

    def predict(self, path: Path) -> VisionResult:
        r = self.table[path.name]
        return VisionResult(severity=r["severity"], damage_pct=r["damage_pct"], confidence=1.0,
                            classes=list(r["classes"]), backend=self.name)


def load_default_vision() -> ModelVision | None:
    """The trained model, or None when it cannot run (file missing, torch/torchvision not installed).
    With None, raster photos are judged unusable and the claim goes to human review: the app still works."""
    if not DEFAULT_MODEL.exists():
        return None
    try:
        return ModelVision(DEFAULT_MODEL)
    except Exception as e:  # ImportError for torch, or a blocked DLL on locked-down PCs
        import sys
        print(f"[vericlaim] vision model unavailable ({type(e).__name__}: {e}). Install torch and torchvision to enable it; "
              "photos will go to human review meanwhile.", file=sys.stderr)
        return None
