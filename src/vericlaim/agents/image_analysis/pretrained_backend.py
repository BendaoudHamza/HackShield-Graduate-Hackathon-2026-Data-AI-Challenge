"""Backend de vision pré-entraîné local pour la détection de dommages carrosserie.

Modèle de référence : ``shanexf/car-damage-yolo11m-ft`` (YOLO11m fine-tuné CarDD).
Usage strictement réservé à l'évaluation prototype/hackathon (Ultralytics AGPL-3.0
et accord de licence CarDD : poids non validés pour un usage commercial libre).
Ce module produit uniquement des constats structurés ``ImageAnalysisOutput`` et ne
prend aucune décision de couverture, de fraude ou de routage.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field

from vericlaim.agents.image_analysis.agent import ImageAnalysisAgent
from vericlaim.agents.image_analysis.interfaces import ImageAnalysisBackend
from vericlaim.agents.image_analysis.models import ImageAnalysisConfig
from vericlaim.agents.image_analysis.svg_backend import SVGFixtureImageBackend
from vericlaim.schemas.evidence import UnitScore
from vericlaim.schemas.multimodal_contracts import (
    BoundingBox,
    ImageAnalysisOutput,
    ImageAnalysisStatus,
)

DEFAULT_MODEL_REPO_ID = "shanexf/car-damage-yolo11m-ft"
DEFAULT_MODEL_REVISION = "0f389e0277d4c92bdeb97f69f6c5a17a76325a02"
DEFAULT_WEIGHT_FILENAME = "damage_best.pt"
DEFAULT_WEIGHT_SHA256 = "c3897968f77c7624a32a269ea6c8d92100f14d4383743f8be353de2f92e2d3e1"
DEFAULT_WEIGHTS_ENV_VAR = "VERICLAIM_DAMAGE_MODEL_PATH"

SUPPORTED_RASTER_EXTENSIONS: frozenset[str] = frozenset({".jpg", ".jpeg", ".png", ".webp"})
_ALLOWED_PIL_FORMATS: frozenset[str] = frozenset({"JPEG", "PNG", "WEBP"})

TARGET_DAMAGE_CLASSES: tuple[str, ...] = (
    "dent",
    "scratch",
    "crack",
    "shattered_glass",
    "broken_lamp",
    "flat_tire",
)

LICENSING_NOTICE = (
    "Prototype/hackathon evaluation only: Ultralytics runtime is AGPL-3.0 and "
    "shanexf/car-damage-yolo11m-ft weights are fine-tuned on CarDD under the CarDD "
    "data license agreement; not commercially cleared or unrestricted."
)

_REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_LOCAL_WEIGHTS_PATH = _REPO_ROOT / "models" / "car-damage-yolo11m-ft" / DEFAULT_WEIGHT_FILENAME

# Process-wide lazy model cache so weights are never reloaded per image or per HTTP request.
_CACHE_LOCK = threading.Lock()
_MODEL_INSTANCE_CACHE: dict[tuple[str, str], Any] = {}


def clear_pretrained_model_cache() -> None:
    """Vide le cache global d'instances de modèles (utile pour les tests)."""
    with _CACHE_LOCK:
        _MODEL_INSTANCE_CACHE.clear()


def resolve_model_weights_path(explicit_path: Path | str | None = None) -> Path:
    """Résout explicitement le chemin local des poids sans téléchargement implicite."""
    if explicit_path is not None and str(explicit_path).strip():
        return Path(explicit_path).expanduser()
    env_path = os.environ.get(DEFAULT_WEIGHTS_ENV_VAR, "").strip()
    if env_path:
        return Path(env_path).expanduser()
    return DEFAULT_LOCAL_WEIGHTS_PATH


def _default_device_resolver() -> str:
    """Sélectionne CUDA si disponible dans PyTorch, sinon CPU."""
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda:0"
    except Exception:  # noqa: BLE001 — fallback CPU sûr si torch/CUDA indisponible
        pass
    return "cpu"


def _default_ultralytics_loader(weights_path: Path) -> Any:
    """Charge paresseusement un modèle Ultralytics YOLO depuis un fichier local."""
    from ultralytics import YOLO

    return YOLO(str(weights_path))


def _scalar_float(value: Any) -> float:
    """Convertit un tenseur/scalaire/tableau mono-élément en float Python."""
    if hasattr(value, "item"):
        return float(value.item())
    if isinstance(value, (list, tuple)) and len(value) == 1:
        return float(value[0])
    return float(value)


def _to_float_list(value: Any) -> list[float]:
    """Convertit un tenseur ou une séquence de coordonnées en liste de floats."""
    if hasattr(value, "tolist"):
        raw = value.tolist()
    else:
        raw = list(value)
    if raw and isinstance(raw[0], (list, tuple)):
        raw = raw[0]
    return [float(x) for x in raw]


def _resolve_class_name(cls_id: int, names: Any) -> str:
    """Résout le nom de classe depuis ``result.names`` ou ``model.names``."""
    if isinstance(names, dict) and cls_id in names:
        return str(names[cls_id]).strip().lower()
    if isinstance(names, (list, tuple)) and 0 <= cls_id < len(names):
        return str(names[cls_id]).strip().lower()
    return f"class_{cls_id}"


def _inspect_raster_image(image_path: Path) -> tuple[str, int, int]:
    """Valide l'intégrité d'une image raster via Pillow et retourne (format, width, height)."""
    with Image.open(image_path) as img:
        img.verify()
    with Image.open(image_path) as img:
        img.load()
        fmt = (img.format or "").upper()
        width, height = img.size
    if fmt not in _ALLOWED_PIL_FORMATS:
        raise ValueError(f"Format raster non autorisé ou inattendu : {fmt or 'inconnu'}.")
    if width <= 0 or height <= 0:
        raise ValueError("Dimensions d'image invalides.")
    return fmt.lower(), int(width), int(height)


class PretrainedCarDamageConfig(BaseModel):
    """Configuration explicite du backend de détection de dommages carrosserie."""

    model_config = ConfigDict(extra="forbid")

    model_path: Path | None = None
    model_repo_id: str = DEFAULT_MODEL_REPO_ID
    model_revision: str = DEFAULT_MODEL_REVISION
    weight_filename: str = DEFAULT_WEIGHT_FILENAME
    confidence_threshold: UnitScore = 0.25
    device: str | None = None
    imgsz: int = Field(default=640, ge=64, le=2048)
    use_shared_model_cache: bool = True


class PretrainedCarDamageBackend:
    """Backend CV local (YOLO11m Ultralytics) implémentant ``ImageAnalysisBackend``.

    Garanties épistémiques :
    - Chargement paresseux et réutilisation du modèle (jamais rechargé à chaque image).
    - Ne déduit jamais la gravité (``severity='unknown'``) à partir de la confiance.
    - Ne déduit jamais la zone carrosserie (``vehicle_zone='zone non identifiee'``)
      à partir d'une boîte englobante seule.
    - Une absence de détection n'est jamais présentée comme preuve d'absence de dommage.
    """

    def __init__(
        self,
        config: PretrainedCarDamageConfig | None = None,
        *,
        model_loader: Callable[[Path], Any] | None = None,
        device_resolver: Callable[[], str] | None = None,
    ) -> None:
        self._config = config or PretrainedCarDamageConfig()
        self._model_loader = model_loader
        self._device_resolver = device_resolver or _default_device_resolver
        self._instance_lock = threading.Lock()
        self._model: Any | None = None
        self._resolved_device: str | None = None

        self.model_name: str = self._config.model_repo_id
        self.model_version: str = self._config.model_revision

    @property
    def weights_path(self) -> Path:
        return resolve_model_weights_path(self._config.model_path)

    def supports_extension(self, extension: str) -> bool:
        return extension.lower() in SUPPORTED_RASTER_EXTENSIONS

    def _resolve_device(self) -> str:
        if self._resolved_device is not None:
            return self._resolved_device
        if self._config.device is not None and self._config.device.strip():
            self._resolved_device = self._config.device.strip()
        else:
            self._resolved_device = self._device_resolver()
        return self._resolved_device

    def _get_or_load_model(self) -> tuple[Any, str, Path]:
        weights = self.weights_path
        if not weights.exists() or not weights.is_file():
            raise FileNotFoundError(
                f"Poids du modèle introuvables : {weights.name} "
                f"(configurer {DEFAULT_WEIGHTS_ENV_VAR} ou model_path)."
            )

        device = self._resolve_device()
        if self._model is not None:
            return self._model, device, weights

        with self._instance_lock:
            if self._model is not None:
                return self._model, device, weights

            # Utiliser le cache global uniquement avec le chargeur par défaut.
            use_global_cache = (
                self._config.use_shared_model_cache and self._model_loader is None
            )
            cache_key = (str(weights.resolve()), device)

            if use_global_cache:
                with _CACHE_LOCK:
                    cached = _MODEL_INSTANCE_CACHE.get(cache_key)
                if cached is not None:
                    self._model = cached
                    return self._model, device, weights

            loader = self._model_loader or _default_ultralytics_loader
            loaded = loader(weights)
            self._model = loaded

            if use_global_cache:
                with _CACHE_LOCK:
                    _MODEL_INSTANCE_CACHE[cache_key] = loaded

            return self._model, device, weights

    def _extract_bounding_boxes(
        self,
        predictions: Any,
        *,
        image_width: int,
        image_height: int,
        fallback_names: Any,
    ) -> list[BoundingBox]:
        if not predictions:
            return []
        first = predictions[0]
        boxes_obj = getattr(first, "boxes", None)
        if boxes_obj is None or len(boxes_obj) == 0:
            return []

        names = getattr(first, "names", None) or fallback_names
        xyxy_seq = getattr(boxes_obj, "xyxy", None)
        conf_seq = getattr(boxes_obj, "conf", None)
        cls_seq = getattr(boxes_obj, "cls", None)
        if xyxy_seq is None or conf_seq is None or cls_seq is None:
            return []

        parsed: list[BoundingBox] = []
        for idx in range(len(boxes_obj)):
            coords = _to_float_list(xyxy_seq[idx])
            if len(coords) != 4:
                continue
            conf = _scalar_float(conf_seq[idx])
            if conf < self._config.confidence_threshold:
                continue
            conf = max(0.0, min(1.0, round(conf, 4)))

            cls_id = int(round(_scalar_float(cls_seq[idx])))
            label = _resolve_class_name(cls_id, names)

            x1 = max(0.0, min(float(image_width), coords[0]))
            y1 = max(0.0, min(float(image_height), coords[1]))
            x2 = max(0.0, min(float(image_width), coords[2]))
            y2 = max(0.0, min(float(image_height), coords[3]))
            x_min, x_max = (x1, x2) if x1 <= x2 else (x2, x1)
            y_min, y_max = (y1, y2) if y1 <= y2 else (y2, y1)

            parsed.append(
                BoundingBox(
                    x_min=round(x_min, 2),
                    y_min=round(y_min, 2),
                    x_max=round(x_max, 2),
                    y_max=round(y_max, 2),
                    label=label,
                    confidence=conf,
                )
            )

        parsed.sort(key=lambda b: b.confidence, reverse=True)
        return parsed

    def analyze(self, image_path: Path, *, source_ref: str) -> ImageAnalysisOutput:
        ext = image_path.suffix.lower()
        if not self.supports_extension(ext):
            return ImageAnalysisOutput(
                source_ref=source_ref,
                detected_damage=None,
                vehicle_zone="zone non identifiee",
                severity="unknown",
                confidence=0.0,
                bounding_boxes=[],
                status="unsupported",
                is_synthetic_fixture=False,
                model_name=self.model_name,
                model_version=self.model_version,
                summary=(
                    f"Extension image non supportée par {self.model_name} ({ext or 'sans extension'}) : "
                    "aucune détection fabriquée."
                ),
                error_message=f"Unsupported image extension: {ext}",
                extraction_metadata={"extension": ext},
            )

        # 1. Validation déterministe du fichier raster avant toute inférence
        try:
            image_format, width, height = _inspect_raster_image(image_path)
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            return ImageAnalysisOutput(
                source_ref=source_ref,
                detected_damage=None,
                vehicle_zone="zone non identifiee",
                severity="unknown",
                confidence=0.0,
                bounding_boxes=[],
                status="failed",
                is_synthetic_fixture=False,
                model_name=self.model_name,
                model_version=self.model_version,
                summary=f"Image raster corrompue ou illisible ({source_ref}) : aucune détection produite.",
                error_message=f"Corrupt or unreadable raster image: {exc}",
                extraction_metadata={
                    "error_code": "corrupt_image",
                    "extension": ext,
                },
            )

        # 2. Chargement paresseux des poids et initialisation du modèle
        try:
            model, device, weights = self._get_or_load_model()
        except FileNotFoundError as exc:
            return ImageAnalysisOutput(
                source_ref=source_ref,
                detected_damage=None,
                vehicle_zone="zone non identifiee",
                severity="unknown",
                confidence=0.0,
                bounding_boxes=[],
                status="failed",
                is_synthetic_fixture=False,
                model_name=self.model_name,
                model_version=self.model_version,
                summary=(
                    f"Poids du modèle de détection de dommages indisponibles pour {source_ref} : "
                    "inférence impossible."
                ),
                error_message=str(exc),
                extraction_metadata={
                    "error_code": "missing_model_weights",
                    "image_format": image_format,
                    "weight_filename": self._config.weight_filename,
                    "model_repo_id": self._config.model_repo_id,
                    "model_revision": self._config.model_revision,
                },
            )
        except Exception as exc:  # noqa: BLE001 — échec propre et observable d'initialisation
            return ImageAnalysisOutput(
                source_ref=source_ref,
                detected_damage=None,
                vehicle_zone="zone non identifiee",
                severity="unknown",
                confidence=0.0,
                bounding_boxes=[],
                status="failed",
                is_synthetic_fixture=False,
                model_name=self.model_name,
                model_version=self.model_version,
                summary=f"Échec d'initialisation du modèle de vision pour {source_ref}.",
                error_message=f"Model initialization failed: {exc}",
                extraction_metadata={
                    "error_code": "model_init_failed",
                    "image_format": image_format,
                    "model_repo_id": self._config.model_repo_id,
                    "model_revision": self._config.model_revision,
                },
            )

        # 3. Inférence sur l'image raster
        try:
            predictions = model.predict(
                source=str(image_path),
                conf=self._config.confidence_threshold,
                device=device,
                imgsz=self._config.imgsz,
                verbose=False,
            )
            boxes = self._extract_bounding_boxes(
                predictions,
                image_width=width,
                image_height=height,
                fallback_names=getattr(model, "names", None),
            )
        except Exception as exc:  # noqa: BLE001 — erreur d'inférence explicite
            return ImageAnalysisOutput(
                source_ref=source_ref,
                detected_damage=None,
                vehicle_zone="zone non identifiee",
                severity="unknown",
                confidence=0.0,
                bounding_boxes=[],
                status="failed",
                is_synthetic_fixture=False,
                model_name=self.model_name,
                model_version=self.model_version,
                summary=f"Échec d'inférence visuelle sur {source_ref}.",
                error_message=f"Model inference failed: {exc}",
                extraction_metadata={
                    "error_code": "inference_failed",
                    "image_format": image_format,
                    "device": device,
                },
            )

        base_metadata: dict[str, Any] = {
            "image_format": image_format,
            "image_width": width,
            "image_height": height,
            "device": device,
            "confidence_threshold": self._config.confidence_threshold,
            "imgsz": self._config.imgsz,
            "detection_count": len(boxes),
            "model_repo_id": self._config.model_repo_id,
            "model_revision": self._config.model_revision,
            "weight_filename": weights.name,
            "licensing_notice": LICENSING_NOTICE,
            "epistemic_limitations": [
                "Model detections are unverified candidates, not confirmed physical damage.",
                "Model confidence is an uncalibrated detection score, not a calibrated probability of correctness.",
                "Severity is not inferred from detection confidence.",
                "Vehicle panel location is not inferred from bounding boxes alone.",
            ],
        }

        # 4. Aucune détection : ne jamais présenter cela comme preuve d'absence de dommage
        if not boxes:
            return ImageAnalysisOutput(
                source_ref=source_ref,
                detected_damage=False,
                damage_type=None,
                vehicle_zone="zone non identifiee",
                severity="unknown",
                confidence=0.0,
                bounding_boxes=[],
                status="no_damage_detected",
                is_synthetic_fixture=False,
                model_name=self.model_name,
                model_version=self.model_version,
                summary=(
                    f"Aucun dommage détecté au-dessus du seuil ({self._config.confidence_threshold:.2f}) "
                    f"sur {source_ref}. L'absence de détection ne constitue pas une preuve d'absence de dommage."
                ),
                warnings=[
                    (
                        f"Aucune détection au-dessus du seuil ({self._config.confidence_threshold:.2f}) "
                        f"sur {source_ref} : absence de détection non assimilable à une preuve d'absence de dommage."
                    )
                ],
                extraction_metadata={
                    **base_metadata,
                    "detected_classes": [],
                    "no_detection_is_not_proof_of_no_damage": True,
                },
            )

        # 5. Détections réelles mappées sans inventer gravité ni panneau carrosserie
        unique_classes = list(dict.fromkeys(box.label for box in boxes))
        top_confidence = boxes[0].confidence
        damage_type = ", ".join(unique_classes)
        status: ImageAnalysisStatus = "analyzed"

        summary = (
            f"{len(boxes)} détection(s) candidate(s) non vérifiée(s) sur {source_ref} "
            f"({damage_type} ; score modèle non calibré max {top_confidence:.2f}). "
            "Model detections are unverified candidates, not confirmed physical damage. "
            "Gravité et panneau carrosserie non déduits par ce modèle seul."
        )

        return ImageAnalysisOutput(
            source_ref=source_ref,
            detected_damage=True,
            damage_type=damage_type,
            vehicle_zone="zone non identifiee",
            severity="unknown",
            confidence=top_confidence,
            bounding_boxes=boxes,
            status=status,
            is_synthetic_fixture=False,
            model_name=self.model_name,
            model_version=self.model_version,
            summary=summary,
            warnings=[],
            extraction_metadata={
                **base_metadata,
                "detected_classes": unique_classes,
            },
        )


class CompositeImageAnalysisBackend:
    """Route les fixtures SVG vers ``SVGFixtureImageBackend`` et les images raster vers un backend CV."""

    def __init__(
        self,
        *,
        svg_backend: ImageAnalysisBackend | None = None,
        raster_backend: ImageAnalysisBackend | None = None,
    ) -> None:
        self._svg_backend: ImageAnalysisBackend = svg_backend or SVGFixtureImageBackend()
        self._raster_backend = raster_backend
        if raster_backend is not None:
            self.model_name = f"{self._svg_backend.model_name}+{raster_backend.model_name}"
            self.model_version = raster_backend.model_version
        else:
            self.model_name = self._svg_backend.model_name
            self.model_version = self._svg_backend.model_version

    def supports_extension(self, extension: str) -> bool:
        ext = extension.lower()
        if self._svg_backend.supports_extension(ext):
            return True
        if self._raster_backend is not None and self._raster_backend.supports_extension(ext):
            return True
        return False

    def analyze(self, image_path: Path, *, source_ref: str) -> ImageAnalysisOutput:
        ext = image_path.suffix.lower()
        if self._svg_backend.supports_extension(ext):
            return self._svg_backend.analyze(image_path, source_ref=source_ref)
        if self._raster_backend is not None and self._raster_backend.supports_extension(ext):
            return self._raster_backend.analyze(image_path, source_ref=source_ref)
        return ImageAnalysisOutput(
            source_ref=source_ref,
            detected_damage=None,
            vehicle_zone="zone non identifiee",
            severity="unknown",
            confidence=0.0,
            bounding_boxes=[],
            status="unsupported",
            is_synthetic_fixture=False,
            model_name=self.model_name,
            model_version=self.model_version,
            summary=(
                f"Format d'image non supporté ({ext or 'sans extension'}) : aucune détection fabriquée."
            ),
            error_message=f"Unsupported image extension: {ext}",
            extraction_metadata={"extension": ext},
        )


def build_default_multimodal_image_agent(
    *,
    model_path: Path | str | None = None,
    config: ImageAnalysisConfig | None = None,
    pretrained_config: PretrainedCarDamageConfig | None = None,
    require_weights_present: bool = False,
) -> ImageAnalysisAgent:
    """Construit un ``ImageAnalysisAgent`` combinant fixtures SVG et détecteur raster local.

    Si des poids locaux sont présents (ou si ``VERICLAIM_DAMAGE_MODEL_PATH`` / ``model_path``
    est configuré explicitement), active ``PretrainedCarDamageBackend`` pour JPG/JPEG/PNG/WEBP
    tout en conservant ``SVGFixtureImageBackend`` pour les fixtures SVG.
    """
    explicit_env = os.environ.get(DEFAULT_WEIGHTS_ENV_VAR, "").strip()
    effective_cfg = pretrained_config or PretrainedCarDamageConfig(
        model_path=Path(model_path) if model_path is not None else None
    )
    resolved = resolve_model_weights_path(effective_cfg.model_path)
    weights_configured = (
        model_path is not None
        or effective_cfg.model_path is not None
        or bool(explicit_env)
        or require_weights_present
    )

    if resolved.is_file() or weights_configured:
        raster_backend: ImageAnalysisBackend | None = PretrainedCarDamageBackend(effective_cfg)
    else:
        raster_backend = None

    composite = CompositeImageAnalysisBackend(
        svg_backend=SVGFixtureImageBackend(),
        raster_backend=raster_backend,
    )
    return ImageAnalysisAgent(backend=composite, config=config)
