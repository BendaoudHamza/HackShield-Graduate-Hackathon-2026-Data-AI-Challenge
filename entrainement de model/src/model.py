"""Object detector builder (YOLO11 primary + fixed TorchVision fallback) and verified exporter."""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from src.utils import (
    backup_checkpoint_verified,
    file_sha256,
    get_id_to_class_name,
    get_yolo_to_vericlaim_id,
)


def _require_torch_and_torchvision() -> tuple[Any, Any]:
    try:
        import torch  # noqa: PLC0415
        import torchvision  # noqa: PLC0415
    except Exception as exc:
        raise ImportError(
            "PyTorch and TorchVision are required. "
            "Install dependencies via `pip install -r requirements.txt` inside Google Colab."
        ) from exc
    return torch, torchvision


def build_yolo_model(architecture: str = "yolo11s", weights_path: Path | str | None = None) -> Any:
    """Instantiate an Ultralytics YOLO11 detector cleanly from pretrained or saved weights."""
    try:
        from ultralytics import YOLO  # noqa: PLC0415
    except Exception as exc:
        raise ImportError(
            "Ultralytics is required for YOLO11 training/export. "
            "Run `pip install -r requirements.txt` inside Google Colab."
        ) from exc

    source = str(weights_path) if weights_path is not None else f"{architecture}.pt"
    return YOLO(source)


def build_detection_model(
    cfg: dict[str, Any],
    mapping: dict[str, Any],
) -> Any:
    """Build TorchVision object detector (fallback path with aligned preprocessing & eval floor)."""
    torch, torchvision = _require_torch_and_torchvision()
    from functools import partial  # noqa: PLC0415

    from torchvision.models.detection import (  # noqa: PLC0415
        FasterRCNN_MobileNet_V3_Large_320_FPN_Weights,
        SSDLite320_MobileNet_V3_Large_Weights,
        fasterrcnn_mobilenet_v3_large_320_fpn,
        ssdlite320_mobilenet_v3_large,
    )
    from torchvision.models.detection.faster_rcnn import FastRCNNPredictor  # noqa: PLC0415
    from torchvision.models.detection.ssdlite import SSDLiteClassificationHead  # noqa: PLC0415

    model_cfg = cfg.get("model", {})
    pre_cfg = cfg.get("preprocessing", {})
    arch = str(
        model_cfg.get("torchvision_fallback_architecture")
        or model_cfg.get("architecture", "ssdlite320_mobilenet_v3_large")
    ).strip()
    if arch.startswith("yolo"):
        arch = "ssdlite320_mobilenet_v3_large"

    pretrained_backbone = bool(model_cfg.get("pretrained_weights", True))
    trainable_layers = int(model_cfg.get("trainable_backbone_layers", 3))
    image_size = int(pre_cfg.get("image_size", 320))
    num_classes = len(mapping.get("classes", [])) + 1

    # Keep eval score threshold low (0.01) so mAP@0.5 sweeps the full PR curve cleanly
    eval_floor = float(model_cfg.get("eval_raw_score_threshold", 0.01))

    if arch == "ssdlite320_mobilenet_v3_large":
        weights = SSDLite320_MobileNet_V3_Large_Weights.DEFAULT if pretrained_backbone else None
        model = ssdlite320_mobilenet_v3_large(
            weights=weights,
            trainable_backbone_layers=trainable_layers if weights is None else None,
        )
        in_channels = [
            int(mod[0][0].in_channels) for mod in model.head.classification_head.module_list
        ]
        num_anchors = model.anchor_generator.num_anchors_per_location()
        model.head.classification_head = SSDLiteClassificationHead(
            in_channels=in_channels,
            num_anchors=num_anchors,
            num_classes=num_classes,
            norm_layer=partial(torch.nn.BatchNorm2d, eps=0.001, momentum=0.03),
        )
    elif arch == "fasterrcnn_mobilenet_v3_large_320_fpn":
        weights = (
            FasterRCNN_MobileNet_V3_Large_320_FPN_Weights.DEFAULT if pretrained_backbone else None
        )
        model = fasterrcnn_mobilenet_v3_large_320_fpn(
            weights=weights,
            trainable_backbone_layers=trainable_layers,
        )
        in_features = int(model.roi_heads.box_predictor.cls_score.in_features)
        model.roi_heads.box_predictor = FastRCNNPredictor(in_features, num_classes)
    else:
        raise ValueError(
            f"Unsupported TorchVision fallback architecture '{arch}'. "
            "Supported: 'ssdlite320_mobilenet_v3_large', 'fasterrcnn_mobilenet_v3_large_320_fpn'."
        )

    # Align internal transform when caller feeds [0, 1] normalized tensors:
    # SSDLite COCO weights expect [-1, +1] -> image_mean=0.5, std=0.5;
    # FasterRCNN ImageNet weights expect standard ImageNet stats.
    if hasattr(model, "transform"):
        model.transform.min_size = (image_size,)
        model.transform.max_size = image_size
        if arch == "ssdlite320_mobilenet_v3_large":
            model.transform.image_mean = [0.5, 0.5, 0.5]
            model.transform.image_std = [0.5, 0.5, 0.5]
        else:
            model.transform.image_mean = [0.485, 0.456, 0.406]
            model.transform.image_std = [0.229, 0.224, 0.225]

    model.score_thresh = eval_floor
    if hasattr(model, "roi_heads"):
        model.roi_heads.score_thresh = eval_floor
        model.roi_heads.nms_thresh = float(model_cfg.get("nms_iou_threshold", 0.45))
        model.roi_heads.detections_per_img = int(model_cfg.get("max_detections_per_image", 50))
    elif hasattr(model, "nms_thresh"):
        model.nms_thresh = float(model_cfg.get("nms_iou_threshold", 0.45))
        model.detections_per_img = int(model_cfg.get("max_detections_per_image", 50))

    _ = torchvision
    return model.to(torch.device("cpu"))


def set_backbone_trainable(model: Any, trainable: bool) -> None:
    """Freeze or unfreeze TorchVision backbone parameters safely."""
    if hasattr(model, "backbone"):
        for param in model.backbone.parameters():
            param.requires_grad = trainable
        if not trainable:
            model.backbone.eval()


def count_parameters(model: Any) -> dict[str, int]:
    """Return exact parameter counts for TorchVision or Ultralytics YOLO models."""
    torch_mod = getattr(model, "model", model)
    params = list(torch_mod.parameters()) if hasattr(torch_mod, "parameters") else []
    total = sum(int(p.numel()) for p in params)
    trainable = sum(int(p.numel()) for p in params if p.requires_grad)
    return {
        "total_params": total,
        "trainable_params": trainable,
        "frozen_params": total - trainable,
    }


def save_checkpoint(
    path: Path,
    *,
    model: Any,
    optimizer: Any,
    epoch: int,
    best_metric: float,
    history: list[dict[str, Any]],
    cfg: dict[str, Any],
    mapping: dict[str, Any],
    verify_backup: bool = True,
) -> Path:
    """Persist PyTorch checkpoint cleanly, verifying backup before any overwrite."""
    torch, _ = _require_torch_and_torchvision()
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if verify_backup and target.exists() and target.stat().st_size > 0:
        backup_checkpoint_verified(target)

    payload = {
        "epoch": epoch,
        "best_metric": best_metric,
        "model_state_dict": model.state_dict(),
        "optimizer_state_dict": optimizer.state_dict() if optimizer is not None else None,
        "history": history,
        "config": cfg,
        "class_mapping": mapping,
        "saved_at": datetime.now(UTC).isoformat(),
    }
    torch.save(payload, str(target))
    return target


def load_checkpoint(
    path: Path,
    model: Any,
    optimizer: Any | None = None,
) -> dict[str, Any]:
    """Restore model (and optional optimizer) weights on CPU."""
    torch, _ = _require_torch_and_torchvision()
    ckpt = torch.load(str(path), map_location=torch.device("cpu"), weights_only=False)
    model.load_state_dict(ckpt["model_state_dict"])
    if optimizer is not None and ckpt.get("optimizer_state_dict") is not None:
        optimizer.load_state_dict(ckpt["optimizer_state_dict"])
    return dict(ckpt)


def export_yolo_model_bundle(
    weights_path: Path,
    cfg: dict[str, Any],
    mapping: dict[str, Any],
    export_dir: Path,
    *,
    profile: dict[str, Any] | None = None,
    metrics_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Export trained YOLO11 model to verified ONNX CPU bundle + VeriClaim manifests."""
    src_weights = Path(weights_path).resolve()
    if not src_weights.exists():
        raise FileNotFoundError(f"Trained YOLO weights not found: '{src_weights}'")

    out_dir = Path(export_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    # Preserve existing exported artifacts before replacing
    dst_weights = out_dir / "model_weights.pt"
    dst_onnx = out_dir / "model.onnx"
    for prev in (dst_weights, dst_onnx):
        if prev.exists() and prev.stat().st_size > 0:
            backup_checkpoint_verified(prev, backup_dir=out_dir / "backups")

    pre_cfg = cfg.get("preprocessing", {})
    model_cfg = cfg.get("model", {})
    export_cfg = cfg.get("export", {})
    active_arch = str(
        (profile or {}).get("architecture") or model_cfg.get("architecture", "yolo11s")
    )
    image_size = int((profile or {}).get("image_size") or pre_cfg.get("image_size", 640))

    shutil.copy2(src_weights, dst_weights)
    yolo = build_yolo_model(active_arch, weights_path=dst_weights)
    params_info = count_parameters(yolo)

    exported_raw = yolo.export(
        format="onnx",
        imgsz=image_size,
        opset=int(export_cfg.get("opset_version", 17)),
        simplify=bool(export_cfg.get("onnx_simplify", True)),
        nms=bool(export_cfg.get("onnx_nms", False)),
        dynamic=False,
    )
    exported_onnx_path = Path(str(exported_raw)).resolve()
    if not exported_onnx_path.exists():
        raise RuntimeError(f"YOLO ONNX export did not produce output file: '{exported_onnx_path}'")
    if exported_onnx_path != dst_onnx:
        shutil.copy2(exported_onnx_path, dst_onnx)

    # Structural ONNX check + CPUExecutionProvider dry-run shape check
    import onnx  # noqa: PLC0415
    import onnxruntime as ort  # noqa: PLC0415

    onnx_model = onnx.load(str(dst_onnx))
    onnx.checker.check_model(onnx_model)

    sess = ort.InferenceSession(str(dst_onnx), providers=["CPUExecutionProvider"])
    in_meta = sess.get_inputs()[0]
    dummy = np.zeros((1, 3, image_size, image_size), dtype=np.float32)
    outputs = sess.run(None, {in_meta.name: dummy})
    out_shapes = [list(np.asarray(o).shape) for o in outputs]

    class_map_path = out_dir / "class_mapping.json"
    class_map_path.write_text(json.dumps(mapping, indent=2), encoding="utf-8")

    yolo_to_vc = get_yolo_to_vericlaim_id(mapping)
    pre_payload = {
        "model_family": "yolo11",
        "architecture": active_arch,
        "image_size": image_size,
        "keep_aspect_ratio": True,
        "pad_value": int(pre_cfg.get("pad_value", 114)),
        "normalize_mean": [0.0, 0.0, 0.0],
        "normalize_std": [1.0, 1.0, 1.0],
        "score_threshold": float(model_cfg.get("score_threshold", 0.25)),
        "eval_raw_score_threshold": float(model_cfg.get("eval_raw_score_threshold", 0.01)),
        "nms_iou_threshold": float(model_cfg.get("nms_iou_threshold", 0.45)),
        "max_detections_per_image": int(model_cfg.get("max_detections_per_image", 50)),
        "yolo_to_vericlaim_id": {str(k): int(v) for k, v in sorted(yolo_to_vc.items())},
        "id_to_class": {str(k): str(v) for k, v in get_id_to_class_name(mapping).items()},
    }
    pre_out_path = out_dir / "preprocessing_config.json"
    pre_out_path.write_text(json.dumps(pre_payload, indent=2), encoding="utf-8")

    manifest = {
        "exported_at": datetime.now(UTC).isoformat(),
        "model_family": "yolo11",
        "architecture": active_arch,
        "input_size": image_size,
        "license": {
            "framework_and_weights": "GNU AGPL-3.0 (Ultralytics YOLO11)",
            "scope_note": (
                "Under Ultralytics AGPL-3.0, the training code, custom-trained weights (.pt), "
                "and derivative exports (model.onnx) inherit AGPL-3.0 obligations. "
                "Open-source/academic distribution under AGPL-3.0 is permitted; proprietary "
                "closed-source commercial deployment requires an Ultralytics Enterprise License "
                "or retraining with the TorchVision BSD-3 fallback."
            ),
        },
        "parameters": params_info,
        "onnx_runtime_verification": {
            "provider": "CPUExecutionProvider",
            "input_name": in_meta.name,
            "input_shape": [1, 3, image_size, image_size],
            "output_shapes": out_shapes,
        },
        "artifacts": {
            "weights_pt": dst_weights.name,
            "weights_sha256": file_sha256(dst_weights),
            "onnx": dst_onnx.name,
            "onnx_sha256": file_sha256(dst_onnx),
            "class_mapping_json": class_map_path.name,
            "preprocessing_config_json": pre_out_path.name,
        },
        "metrics_summary": metrics_summary or {},
    }
    manifest_path = out_dir / "model_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def export_model_bundle(
    model: Any,
    cfg: dict[str, Any],
    mapping: dict[str, Any],
    export_dir: Path,
    *,
    metrics_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Export TorchVision fallback weights + ONNX bundle safely with backup verification."""
    torch, _ = _require_torch_and_torchvision()
    export_dir = Path(export_dir)
    export_dir.mkdir(parents=True, exist_ok=True)

    pre_cfg = cfg.get("preprocessing", {})
    model_cfg = cfg.get("model", {})
    export_cfg = cfg.get("export", {})
    arch = str(model_cfg.get("torchvision_fallback_architecture", "ssdlite320_mobilenet_v3_large"))
    image_size = int(pre_cfg.get("image_size", 320))

    weights_path = export_dir / "model_weights.pt"
    if weights_path.exists() and weights_path.stat().st_size > 0:
        backup_checkpoint_verified(weights_path, backup_dir=export_dir / "backups")

    model_cpu = model.to(torch.device("cpu")).eval()
    torch.save(model_cpu.state_dict(), str(weights_path))

    class_map_path = export_dir / "class_mapping.json"
    class_map_path.write_text(json.dumps(mapping, indent=2), encoding="utf-8")

    mean = [0.5, 0.5, 0.5] if arch == "ssdlite320_mobilenet_v3_large" else [0.485, 0.456, 0.406]
    std = [0.5, 0.5, 0.5] if arch == "ssdlite320_mobilenet_v3_large" else [0.229, 0.224, 0.225]
    pre_out_path = export_dir / "preprocessing_config.json"
    pre_payload = {
        "model_family": "torchvision",
        "architecture": arch,
        "score_threshold": float(model_cfg.get("score_threshold", 0.35)),
        "eval_raw_score_threshold": float(model_cfg.get("eval_raw_score_threshold", 0.01)),
        "nms_iou_threshold": float(model_cfg.get("nms_iou_threshold", 0.45)),
        "image_size": image_size,
        "keep_aspect_ratio": bool(pre_cfg.get("keep_aspect_ratio", True)),
        "pad_value": int(pre_cfg.get("pad_value", 114)),
        "normalize_mean": mean,
        "normalize_std": std,
        "id_to_class": {str(k): str(v) for k, v in get_id_to_class_name(mapping).items()},
    }
    pre_out_path.write_text(json.dumps(pre_payload, indent=2), encoding="utf-8")

    class _OnnxDetectorWrapper(torch.nn.Module):
        def __init__(self, det_model: Any) -> None:
            super().__init__()
            self.det_model = det_model

        def forward(self, image_batch: Any) -> tuple[Any, Any, Any]:
            outputs = self.det_model([image_batch[0]])
            out = outputs[0]
            return out["boxes"], out["labels"], out["scores"]

    wrapper = _OnnxDetectorWrapper(model_cpu).eval()
    dummy = torch.zeros((1, 3, image_size, image_size), dtype=torch.float32)

    onnx_path: Path | None = None
    onnx_error: str | None = None
    if bool(export_cfg.get("export_onnx", True)):
        candidate_onnx = export_dir / "model.onnx"
        try:
            torch.onnx.export(
                wrapper,
                (dummy,),
                str(candidate_onnx),
                input_names=["images"],
                output_names=["boxes", "labels", "scores"],
                opset_version=int(export_cfg.get("opset_version", 17)),
                do_constant_folding=True,
                dynamo=False,
            )
            import onnx  # noqa: PLC0415

            onnx.checker.check_model(onnx.load(str(candidate_onnx)))
            onnx_path = candidate_onnx
        except Exception as exc:
            onnx_error = str(exc)

    manifest = {
        "exported_at": datetime.now(UTC).isoformat(),
        "model_family": "torchvision",
        "architecture": arch,
        "license": {"framework_and_weights": "BSD-3-Clause (TorchVision)"},
        "parameters": count_parameters(model_cpu),
        "artifacts": {
            "weights_pt": weights_path.name,
            "onnx": onnx_path.name if onnx_path else None,
            "class_mapping_json": class_map_path.name,
            "preprocessing_config_json": pre_out_path.name,
        },
        "export_notes": {"onnx_error": onnx_error},
        "metrics_summary": metrics_summary or {},
    }
    (export_dir / "model_manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    return manifest
