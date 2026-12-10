"""Local document-AI backends. No external API: every endpoint must resolve to this machine.

  * NuExtractBackend  - numind/NuExtract3 (Apache-2.0) served LOCALLY by llama.cpp `llama-server`
                        (GGUF Q4_K_M + mmproj, runs on CPU) or by vLLM on a local GPU. OpenAI-compatible
                        API on 127.0.0.1; the JSON template is passed via chat_template_kwargs.
  * ConstatVLMBackend - Qwen/Qwen3-VL-8B-Instruct + LoRA hasanbasbunar/qwen3-vl-8b-constat-amiable-lora
                        (Apache-2.0) with transformers + peft. Needs a CUDA GPU (4-bit: ~8 GB VRAM).
                        Trained on SYNTHETIC European constats (17 boxes) only.

Every call returns (data, meta). Failures raise BackendUnavailable with a readable reason;
callers fall back to OCR and route to a human. Results are cached by file hash.
"""
from __future__ import annotations

import base64
import hashlib
import io
import ipaddress
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .config import MODELS_DIR, ROOT

NUEXTRACT_URL = os.environ.get("VERICLAIM_NUEXTRACT_URL", "http://127.0.0.1:8081/v1")
NUEXTRACT_TIMEOUT = float(os.environ.get("VERICLAIM_NUEXTRACT_TIMEOUT", "900"))
CONSTAT_BASE = Path(os.environ.get("VERICLAIM_CONSTAT_BASE", MODELS_DIR / "Qwen3-VL-8B-Instruct"))
CONSTAT_LORA = Path(os.environ.get("VERICLAIM_CONSTAT_LORA", MODELS_DIR / "qwen3-vl-8b-constat-amiable-lora"))
CACHE_DIR = Path(os.environ.get("VERICLAIM_DOCAI_CACHE", ROOT / "var" / "docai-cache"))
MAX_SIDE = int(os.environ.get("VERICLAIM_DOCAI_MAX_SIDE", "1600"))
MIN_SIDE = int(os.environ.get("VERICLAIM_DOCAI_MIN_SIDE", "1200"))
CACHE_VERSION = "v2"


class BackendUnavailable(RuntimeError):
    pass


def assert_local(url: str) -> None:
    """Refuse any endpoint that is not loopback or a private LAN address (no cloud inference)."""
    host = urlparse(url).hostname or ""
    try:
        addrs = {ai[4][0] for ai in socket.getaddrinfo(host, None)}
    except socket.gaierror as exc:
        raise BackendUnavailable(f"hote introuvable : {host}") from exc
    for a in addrs:
        ip = ipaddress.ip_address(a.split("%")[0])
        if not (ip.is_loopback or ip.is_private):
            raise BackendUnavailable(f"{host} n'est pas local ({a}) : inference distante interdite")


def file_hash(paths: list[Path], extra: str = "") -> str:
    h = hashlib.sha256(extra.encode())
    for p in paths:
        h.update(Path(p).read_bytes())
    return h.hexdigest()[:24]


def _cache_get(key: str) -> Any | None:
    p = CACHE_DIR / f"{key}.json"
    if p.exists():
        try:
            return json.loads(p.read_text("utf-8"))
        except ValueError:
            return None
    return None


def _cache_put(key: str, value: Any) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    (CACHE_DIR / f"{key}.json").write_text(json.dumps(value, ensure_ascii=False, indent=1), "utf-8")


def document_images(path: Path, max_pages: int = 3) -> list[tuple[int, bytes]]:
    """Return [(page_number, PNG bytes)] for an image or the first pages of a PDF."""
    from PIL import Image

    path = Path(path)
    out: list[tuple[int, bytes]] = []
    if path.suffix.lower() == ".pdf":
        import pymupdf

        with pymupdf.open(path) as doc:
            for i, page in enumerate(doc):
                if i >= max_pages:
                    break
                out.append((i + 1, page.get_pixmap(dpi=150).tobytes("png")))
    else:
        out.append((1, path.read_bytes()))
    norm = []
    for page, data in out:
        im = Image.open(io.BytesIO(data)).convert("RGB")
        scale = MAX_SIDE / max(im.size)
        if scale < 1:
            im = im.resize((int(im.width * scale), int(im.height * scale)))
        elif max(im.size) < MIN_SIDE:  # thumbnails / phone screenshots: upscale so the VLM can read small print
            f = MIN_SIDE / max(im.size)
            im = im.resize((int(im.width * f), int(im.height * f)), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "PNG")
        norm.append((page, buf.getvalue()))
    return norm


def parse_json(text: str) -> Any:
    t = text.strip()
    t = re.sub(r"^<think>.*?</think>", "", t, flags=re.S).strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S).strip()
    try:
        return json.loads(t)
    except ValueError:
        m = re.search(r"\{.*\}", t, flags=re.S)
        if m:
            return json.loads(m.group(0))
        raise


# ------------------------------------------------------------------ NuExtract3
class NuExtractBackend:
    name = "nuextract3"

    def __init__(self, url: str = NUEXTRACT_URL, model: str = "NuExtract3", timeout: float = NUEXTRACT_TIMEOUT):
        self.url, self.model, self.timeout = url.rstrip("/"), model, timeout

    def available(self) -> tuple[bool, str]:
        try:
            assert_local(self.url)
            with urllib.request.urlopen(self.url.rsplit("/v1", 1)[0] + "/health", timeout=3) as r:
                return r.status == 200, "ok"
        except BackendUnavailable as exc:
            return False, str(exc)
        except (urllib.error.URLError, OSError) as exc:
            return False, f"serveur NuExtract injoignable sur {self.url} ({exc}). Lancez scripts/start_nuextract"

    def extract(self, template: dict, path: Path | None = None, text: str | None = None,
                instructions: str | None = None, max_pages: int = 3, max_tokens: int = 2048) -> tuple[dict, dict]:
        assert_local(self.url)
        paths = [Path(path)] if path else []
        key = "nx-" + file_hash(paths, CACHE_VERSION + json.dumps(template, sort_keys=True) + (text or "") + (instructions or ""))
        cached = _cache_get(key)
        if cached:
            return cached["data"], {**cached["meta"], "cached": True}
        content: list[dict] = []
        pages = []
        if path:
            for page, png in document_images(Path(path), max_pages):
                pages.append(page)
                content.append({"type": "image_url",
                                "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}})
        if text:
            content.append({"type": "text", "text": text})
        kwargs: dict[str, Any] = {"template": json.dumps(template, indent=4, ensure_ascii=False), "enable_thinking": False}
        messages = [{"role": "user", "content": content}]
        if instructions:
            messages.insert(0, {"role": "developer", "content": instructions})
        body = {"model": self.model, "temperature": 0.2, "max_tokens": max_tokens, "messages": messages,
                "chat_template_kwargs": kwargs}
        req = urllib.request.Request(self.url + "/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                resp = json.loads(r.read())
        except (urllib.error.URLError, OSError) as exc:
            raise BackendUnavailable(f"NuExtract : {exc}") from exc
        raw = resp["choices"][0]["message"].get("content") or ""
        try:
            data = parse_json(raw)
        except ValueError as exc:
            raise BackendUnavailable(f"NuExtract a renvoye un JSON invalide : {raw[:200]!r}") from exc
        meta = {"backend": self.name, "model": "numind/NuExtract3 (GGUF Q4_K_M via llama.cpp)", "pages": pages,
                "latency_s": round(time.perf_counter() - t0, 1), "usage": resp.get("usage"), "cached": False}
        _cache_put(key, {"data": data, "meta": meta})
        return data, meta


# ------------------------------------------------------------- Qwen3-VL constat LoRA
class ConstatVLMBackend:
    name = "qwen3vl-constat-lora"
    _lock = threading.Lock()
    _model = _proc = None

    def __init__(self, base: Path = CONSTAT_BASE, lora: Path = CONSTAT_LORA):
        self.base, self.lora = Path(base), Path(lora)

    def available(self) -> tuple[bool, str]:
        try:
            import torch
        except ImportError:
            return False, "torch manquant"
        if not torch.cuda.is_available():
            return False, "GPU CUDA requis pour Qwen3-VL-8B (8 Go VRAM en 4-bit) : non detecte"
        if not (self.base / "config.json").exists() or not (self.lora / "adapter_config.json").exists():
            return False, f"poids absents ({self.base}, {self.lora}) : python scripts/download_models.py --constat-vlm"
        return True, "ok"

    def _load(self):
        ok, why = self.available()
        if not ok:
            raise BackendUnavailable(why)
        with self._lock:
            if ConstatVLMBackend._model is not None:
                return
            import torch
            from peft import PeftModel
            from transformers import AutoProcessor, Qwen3VLForConditionalGeneration

            kw: dict[str, Any] = {"device_map": "auto", "local_files_only": True}
            try:
                from transformers import BitsAndBytesConfig
                kw["quantization_config"] = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                               bnb_4bit_compute_dtype=torch.bfloat16)
            except ImportError:
                kw["torch_dtype"] = torch.bfloat16
            base = Qwen3VLForConditionalGeneration.from_pretrained(self.base, **kw)
            ConstatVLMBackend._model = PeftModel.from_pretrained(base, self.lora, local_files_only=True).eval()
            ConstatVLMBackend._proc = AutoProcessor.from_pretrained(self.lora, local_files_only=True)

    def extract(self, path: Path) -> tuple[dict, dict]:
        key = "qc-" + file_hash([Path(path)])
        cached = _cache_get(key)
        if cached:
            return cached["data"], {**cached["meta"], "cached": True}
        self._load()
        import torch
        from PIL import Image

        system = (self.lora / "prompts" / "new_system_prompt.md").read_text("utf-8")
        instr = (self.lora / "prompts" / "instruction.txt").read_text("utf-8")
        page, png = document_images(Path(path), 1)[0]
        img = Image.open(io.BytesIO(png)).convert("RGB")
        messages = [{"role": "system", "content": [{"type": "text", "text": system}]},
                    {"role": "user", "content": [{"type": "image", "image": img}, {"type": "text", "text": instr}]}]
        proc, model = ConstatVLMBackend._proc, ConstatVLMBackend._model
        inputs = proc.apply_chat_template(messages, tokenize=True, add_generation_prompt=True, return_dict=True,
                                          return_tensors="pt").to(model.device)
        t0 = time.perf_counter()
        with torch.no_grad():
            out = model.generate(**inputs, max_new_tokens=3000, do_sample=False)
        raw = proc.batch_decode(out[:, inputs["input_ids"].shape[1]:], skip_special_tokens=True)[0]
        data = parse_json(raw)
        meta = {"backend": self.name, "model": "Qwen3-VL-8B-Instruct + constat-amiable LoRA", "pages": [page],
                "latency_s": round(time.perf_counter() - t0, 1), "cached": False}
        _cache_put(key, {"data": data, "meta": meta})
        return data, meta
