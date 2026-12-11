"""Image embedders (owner: AI). `color-texture-v1` needs only numpy+Pillow; `resnet18` needs torch+torchvision."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageFile

ImageFile.LOAD_TRUNCATED_IMAGES = True


class ColorTextureEmbedder:
    name = "color-texture-v1"

    def embed(self, path: Path) -> np.ndarray:
        with Image.open(path) as im:
            im.draft("RGB", (320, 320))
            im = im.convert("RGB").resize((128, 128), Image.Resampling.BILINEAR)
        arr = np.asarray(im, dtype=np.float32) / 255.0
        hsv = np.asarray(im.convert("HSV"), dtype=np.float32) / 255.0
        hist = np.histogramdd(hsv.reshape(-1, 3), bins=(8, 4, 4), range=((0, 1),) * 3)[0].ravel()
        hist = hist / max(hist.sum(), 1.0)
        gray = arr.mean(axis=2)
        grad = np.abs(np.diff(gray, axis=1))[:-1, :] + np.abs(np.diff(gray, axis=0))[:, :-1]
        cells = []
        for src in (gray[:126, :126], grad[:126, :126]):
            blocks = src.reshape(6, 21, 6, 21)
            cells += [blocks.mean(axis=(1, 3)).ravel(), blocks.std(axis=(1, 3)).ravel()]
        glob = np.array([arr.mean(), arr.std(), grad.mean(), (grad > 0.1).mean()])
        return np.concatenate([hist, *cells, glob]).astype(np.float32)

    def embed_many(self, paths: list[Path]) -> np.ndarray:
        return np.stack([self.embed(p) for p in paths])


class ResNetEmbedder:
    """ImageNet-pretrained ResNet-18 (512-d). Downloads weights on first use (needs internet on YOUR machine)."""
    name = "resnet18"

    def __init__(self) -> None:
        import torch
        from torchvision.models import ResNet18_Weights, resnet18
        w = ResNet18_Weights.DEFAULT
        m = resnet18(weights=w)
        m.fc = torch.nn.Identity()
        self.model, self.tf, self.torch = m.eval(), w.transforms(), torch

    def embed_many(self, paths: list[Path], batch: int = 32) -> np.ndarray:
        out = []
        with self.torch.no_grad():
            for i in range(0, len(paths), batch):
                xs = []
                for p in paths[i:i + batch]:
                    with Image.open(p) as im:
                        im.draft("RGB", (512, 512))
                        xs.append(self.tf(im.convert("RGB")))
                out.append(self.model(self.torch.stack(xs)).numpy())
        return np.concatenate(out)

    def embed(self, path: Path) -> np.ndarray:
        return self.embed_many([path])[0]


def get_embedder(name: str):
    if name == "color-texture-v1":
        return ColorTextureEmbedder()
    if name == "resnet18":
        return ResNetEmbedder()
    if name == "resnet18-ft":
        from .finetune import ResNetFTEmbedder
        return ResNetFTEmbedder()
    raise ValueError(f"unknown embedder: {name}")
