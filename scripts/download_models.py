"""Download the pretrained weights into models/ (the only step that needs internet).

  python scripts/download_models.py                 # classifier + car parts + 2 YOLO11m damage models + TabPFN
  python scripts/download_models.py --nuextract     # + NuExtract3 GGUF (2.8 GB + 0.7 GB) for llama.cpp
  python scripts/download_models.py --constat-vlm   # + Qwen3-VL-8B (~17 GB) + constat LoRA (GPU only)

Afterwards VeriClaim runs fully offline (set HF_HUB_OFFLINE=1).
The VehiDE damage model (models/damage/best.pt) is the team's own checkpoint: copy it there.
"""
import argparse
import hashlib
import shutil
import sys
import urllib.request
from pathlib import Path

from huggingface_hub import hf_hub_download, snapshot_download

MODELS = Path(__file__).resolve().parent.parent / "models"
YOLO11M_URL = "https://media.githubusercontent.com/media/ReverendBayes/YOLO11m-Car-Damage-Detector/main/trained.pt"
YOLO11M_SHA256 = "40d324e82d8a9cef052d747bba1b65ba70e66fa2153cc832570370128d2c3818"
TABPFN_URL = "https://storage.googleapis.com/tabpfn-v2-model-files/05152025/tabpfn-v2-classifier.ckpt"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nuextract", action="store_true")
    ap.add_argument("--constat-vlm", action="store_true")
    ap.add_argument("--whisper", action="store_true", help="faster-whisper small (audio declaration, ~480 MB)")
    ap.add_argument("--zeroshot", action="store_true", help="multilingual zero-shot NLI (claim-domain routing)")
    ap.add_argument("--embeddings", action="store_true", help="multilingual-e5-small (dense leg of the hybrid RAG)")
    ap.add_argument("--all-optional", action="store_true", help="--whisper --zeroshot --embeddings")
    a = ap.parse_args()
    snapshot_download("AyoubChLin/XLM-RoBERTa-CompanyDocs-v2", local_dir=MODELS / "XLM-RoBERTa-CompanyDocs-v2",
                      allow_patterns=["config.json", "model.safetensors", "tokenizer.json", "tokenizer_config.json"])
    (MODELS / "carparts").mkdir(parents=True, exist_ok=True)
    shutil.copy(hf_hub_download("konst22/yolo11n-carparts-seg", "best.pt"), MODELS / "carparts" / "yolo11n-carparts-seg.pt")
    dst = MODELS / "damage" / "yolo11m-cardd.pt"
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists() or sha256(dst) != YOLO11M_SHA256:
        print("downloading YOLO11m (CarDD) 40 MB ...")
        urllib.request.urlretrieve(YOLO11M_URL, dst)  # git-lfs media URL (the repo zip only holds a pointer)
    if sha256(dst) != YOLO11M_SHA256:
        print("WARNING: yolo11m-cardd.pt checksum mismatch", file=sys.stderr)
    # YOLO11m fine-tuned on CarDD + clean-car negatives (val mAP50 0.924) - preferred damage model
    ft = MODELS / "damage" / "yolo11m-cardd-ft.pt"
    if not ft.exists():
        try:
            shutil.copy(hf_hub_download("shanexf/car-damage-yolo11m-ft", "damage_best.pt"), ft)
        except Exception as exc:  # noqa: BLE001
            print(f"WARNING: shanexf/car-damage-yolo11m-ft not downloaded ({exc})", file=sys.stderr)
    # TabPFN v2 classifier (fraud second opinion), ~29 MB, public bucket of Prior Labs
    tp = MODELS / "tabpfn" / "tabpfn-v2-classifier.ckpt"
    if not tp.exists():
        tp.parent.mkdir(parents=True, exist_ok=True)
        try:
            print("downloading TabPFN v2 classifier 29 MB ...")
            urllib.request.urlretrieve(TABPFN_URL, tp)
        except Exception as exc:  # noqa: BLE001
            print(f"WARNING: TabPFN not downloaded ({exc}) - gradient boosting fallback will be used", file=sys.stderr)
    # OCR models ship inside the rapidocr_onnxruntime wheel: nothing to download.
    rf = MODELS / "rfdetr"
    if not (rf / "checkpoint_damage.pth").exists():
        print("OPTIONAL: RF-DETR (AutoScan AI) checkpoints are on Google Drive, see the README of "
              "github.com/Tarpit59/car-damage-and-parts-segmentation -> copy them to models/rfdetr/"
              "checkpoint_damage.pth and checkpoint_parts.pth, then pip install rfdetr")
    if a.whisper or a.all_optional:  # pip install faster-whisper
        snapshot_download("Systran/faster-whisper-small", local_dir=MODELS / "whisper" / "faster")
    if a.zeroshot or a.all_optional:
        snapshot_download("MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7", local_dir=MODELS / "zeroshot",
                          allow_patterns=["*.json", "*.safetensors", "*.model", "*.txt"])
    if a.embeddings or a.all_optional:  # pip install sentence-transformers
        snapshot_download("intfloat/multilingual-e5-small", local_dir=MODELS / "embeddings",
                          ignore_patterns=["*.onnx", "onnx/*", "*.bin", "*.h5", "*.ot"])
    if a.nuextract:
        for f in ("NuExtract3-Q4_K_M.gguf", "mmproj-NuExtract3-BF16.gguf"):
            hf_hub_download("numind/NuExtract3-GGUF", f, local_dir=MODELS / "nuextract")
    if a.constat_vlm:
        snapshot_download("Qwen/Qwen3-VL-8B-Instruct", local_dir=MODELS / "Qwen3-VL-8B-Instruct")
        snapshot_download("hasanbasbunar/qwen3-vl-8b-constat-amiable-lora", local_dir=MODELS / "qwen3-vl-8b-constat-amiable-lora")
    if not (MODELS / "damage" / "best.pt").exists():
        print("NOTE: copy your VehiDE checkpoint to models/damage/best.pt (optional second damage model)")
    for f in sorted(MODELS.rglob("*")):
        if f.is_file() and ".cache" not in f.parts and f.stat().st_size > 1_000_000:
            print(f"  {f.relative_to(MODELS)}  {f.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
