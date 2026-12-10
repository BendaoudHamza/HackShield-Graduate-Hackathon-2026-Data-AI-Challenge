"""Local damage-type classifier (EfficientNet-B0 fine-tuned on VehiDE), shared by training and the image agent.

It predicts the 7 VehiDE damage classes (multi-label). VehiDE has no zone labels, so it cannot say where
on the car the damage is, and it never saw undamaged cars, so it cannot say "no damage" either.
torch is imported lazily: the rest of the pipeline works without it.
"""
from __future__ import annotations

from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WEIGHTS = ROOT / "models" / "damage-effnet-b0.pt"
IMG_SIZE = 448

# VehiDE class -> (English meaning, damage types accepted as correct; the first one is what we predict)
CLASSES = {
    "tray_son": ("paint scratch", ["scratch"]),
    "mop_lom": ("dent", ["dent"]),
    "rach": ("tear", ["crack", "broken_part"]),
    "vo_kinh": ("broken glass", ["broken_part", "crack"]),
    "be_den": ("broken lamp", ["broken_part", "crack"]),
    "mat_bo_phan": ("missing part", ["broken_part"]),
    "thung": ("puncture", ["broken_part", "crack"]),
}
NAMES = list(CLASSES)


def available() -> bool:
    """The trained weights are committed, but PyTorch is a large optional install."""
    from importlib.util import find_spec
    return WEIGHTS.is_file() and find_spec("torch") is not None and find_spec("torchvision") is not None


def build(pretrained: bool):
    from torch import nn
    from torchvision.models import EfficientNet_B0_Weights, efficientnet_b0
    model = efficientnet_b0(weights=EfficientNet_B0_Weights.IMAGENET1K_V1 if pretrained else None)
    model.classifier[1] = nn.Linear(model.classifier[1].in_features, len(NAMES))
    return model


def eval_transform():
    from torchvision import transforms as T
    return T.Compose([T.Resize((IMG_SIZE, IMG_SIZE)), T.ToTensor(),
                      T.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])])


@cache
def _load():
    import torch
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = build(pretrained=False)
    model.load_state_dict(torch.load(WEIGHTS, map_location="cpu"))
    return model.to(device).eval(), device


def predict(image) -> dict[str, float]:
    """PIL image -> probability per VehiDE class."""
    import torch
    model, device = _load()
    with torch.no_grad():
        probs = torch.sigmoid(model(eval_transform()(image.convert("RGB")).unsqueeze(0).to(device)))[0]
    return {name: round(float(p), 4) for name, p in zip(NAMES, probs)}
