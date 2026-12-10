"""OCR router benchmark on a synthetic, reproducible corpus of scanned estimates.

Why synthetic: the hackathon data contains a single (text) estimate, and real
estimates would carry personal data. Every document here is generated from a
fixed seed with FICTITIOUS values, so the ground truth (text and fields) is
known exactly. The official files (expected-*.json) are never read.

Corpus: N estimates x degradations (clean, low_res, blur, noise, skew, jpeg,
photo). Half the documents are image-only PDFs (scanned-PDF route), the rest
PNG/JPEG images. Each page goes through the REAL document agent route
(analyze_document): RapidOCR -> regex fields -> optional OpenAI fallback.

Metrics: CER, CER without spaces, WER, field accuracy (reference, date,
total TTC, vehicle), latency per page (mean, p95), LLM calls / tokens / cost.

Usage:
  python -m backend.multimodal.ocr.benchmark generate [--n 20]
  python -m backend.multimodal.ocr.benchmark run [--with-openai] [--limit K]
"""

from __future__ import annotations

from backend.multimodal.common.env import getenv
import argparse
import io
import json
import os
import random
import re
import statistics
import time
import unicodedata
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[3]
CORPUS = ROOT / "data" / "ocr-bench"
RESULTS = ROOT / "results" / "multimodal"
SEED = 20261209
# held-out corpus: generated AFTER the OCR corrections were written, used only to measure them
HELDOUT_SEED = 20261210
HELDOUT = ROOT / "data" / "ocr-bench-heldout"
DEGRADATIONS = ["clean", "low_res", "blur", "noise", "skew", "jpeg", "photo"]
FONT_CANDIDATES = ["arial.ttf", "times.ttf", "cour.ttf", "calibri.ttf", "verdana.ttf", "georgia.ttf"]

# --- fictitious content ------------------------------------------------------------
MODELS = ["modele fictif VC-01", "Citadine fictive CF-3", "Berline fictive BX-7", "SUV fictif SX-2",
          "Utilitaire fictif UT-5", "Compacte fictive KC-9"]
ZONES = ["aile avant gauche", "portière avant gauche", "pare-chocs avant", "pare-chocs arrière",
         "capot", "hayon", "portière arrière droite", "rétroviseur droit", "phare avant droit"]
ITEMS = ["Dépose / repose", "Peinture", "Main d'oeuvre carrosserie", "Pièce de rechange",
         "Ingrédients peinture", "Redressage", "Contrôle géométrie"]
REF_LABELS = ["Référence", "Reference", "N° de devis", "Numéro de devis"]
DATE_LABELS = ["Date du devis", "Date d'émission", "Date"]
TOTAL_LABELS = ["Montant total TTC", "Total TTC"]
VEHICLE_LABELS = ["Véhicule", "Vehicule", "Modèle"]
ZONE_LABELS = ["Zones endommagées", "Zone", "Pièces endommagées"]


def _fmt_amount(v: float, style: int) -> str:
    whole, cents = f"{v:.2f}".split(".")
    groups = f"{int(whole):,}".replace(",", " ")
    if style == 0:
        return f"{groups},{cents} €"
    if style == 1:
        return f"{int(whole):,}".replace(",", ".") + f",{cents} EUR"
    return f"{whole}.{cents} EUR"


def _fmt_date(d: date, style: int) -> str:
    return d.isoformat() if style == 0 else d.strftime("%d/%m/%Y")


def make_document(rng: random.Random, idx: int) -> dict[str, Any]:
    ref = f"DEV-{rng.choice(['A', 'B', 'K', 'R'])}{rng.randint(100, 9999)}"
    when = date(2026, 1, 1) + timedelta(days=rng.randint(0, 340))
    vehicle = rng.choice(MODELS)
    zones = rng.sample(ZONES, rng.randint(1, 3))
    items = []
    for name in rng.sample(ITEMS, rng.randint(2, 5)):
        items.append((name, rng.randint(1, 4), round(rng.uniform(25, 620), 2)))
    ht = round(sum(q * p for _, q, p in items), 2)
    tva = round(ht * 0.20, 2)
    ttc = round(ht + tva, 2)
    a_style, d_style = rng.randint(0, 2), rng.randint(0, 1)
    lines = [
        "GARAGE FICTIF " + rng.choice(["DU CENTRE", "DES ALPES", "SYNTHESE", "EXEMPLE"]) + " - DEVIS DE REPARATION",
        "Document synthétique généré pour évaluation - aucune donnée réelle",
        f"{rng.choice(REF_LABELS)}: {ref}",
        f"{rng.choice(DATE_LABELS)}: {_fmt_date(when, d_style)}",
        f"{rng.choice(VEHICLE_LABELS)}: {vehicle}",
        f"{rng.choice(ZONE_LABELS)}: {', '.join(zones)}",
        "Désignation | Qté | Prix unitaire",
    ]
    lines += [f"{n} | {q} | {_fmt_amount(p, a_style)}" for n, q, p in items]
    lines += [
        f"Total HT: {_fmt_amount(ht, a_style)}",
        f"TVA 20 %: {_fmt_amount(tva, a_style)}",
        f"{rng.choice(TOTAL_LABELS)}: {_fmt_amount(ttc, a_style)}",
    ]
    return {"doc_id": f"ocrb-{idx:03d}", "lines": lines,
            "fields": {"document_reference": ref, "estimate_date": when.isoformat(),
                       "total_ttc": ttc, "vehicle": vehicle}}


def _font(name: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for base in (Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts", Path("/usr/share/fonts/truetype/dejavu")):
        p = base / name
        if p.exists():
            return ImageFont.truetype(str(p), size)
    try:
        return ImageFont.truetype("DejaVuSans.ttf", size)
    except OSError:
        return ImageFont.load_default(size)


def render_page(lines: list[str], font_name: str, dpi: int = 200) -> Image.Image:
    """A4-ish page at `dpi`, 11 pt text."""
    w, h = int(8.27 * dpi), int(11.69 * dpi)
    size = int(11 / 72 * dpi)
    im = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(im)
    f = _font(font_name, size)
    y = int(0.8 * dpi)
    for i, line in enumerate(lines):
        d.text((int(0.8 * dpi), y), line, fill=0, font=_font(font_name, int(size * 1.25)) if i == 0 else f)
        y += int(size * (2.2 if i in (1, 5) else 1.7))
    return im


def degrade(im: Image.Image, kind: str, rng: random.Random) -> Image.Image:
    if kind == "clean":
        return im
    if kind == "low_res":  # ~100 dpi fax-like
        small = im.resize((im.width // 2, im.height // 2), Image.BILINEAR)
        return small
    if kind == "blur":
        return im.filter(ImageFilter.GaussianBlur(1.6))
    if kind == "noise":
        a = np.asarray(im).astype(np.float32)
        a += np.random.default_rng(rng.randint(0, 2**31)).normal(0, 28, a.shape)
        sp = np.random.default_rng(rng.randint(0, 2**31)).random(a.shape)
        a[sp < 0.01] = 0
        a[sp > 0.99] = 255
        return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    if kind == "skew":
        return im.rotate(rng.choice([-1, 1]) * rng.uniform(1.5, 3.5), expand=True, fillcolor=255, resample=Image.BICUBIC)
    if kind == "jpeg":
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=18)
        return Image.open(io.BytesIO(buf.getvalue())).convert("L")
    if kind == "photo":  # perspective + uneven lighting + slight blur
        w, h = im.size
        dx, dy = int(w * 0.05), int(h * 0.03)
        coeffs = _perspective_coeffs([(0, 0), (w, 0), (w, h), (0, h)],
                                     [(dx, dy), (w - dx // 3, 0), (w, h - dy), (0, h)])
        im = im.transform((w, h), Image.PERSPECTIVE, coeffs, Image.BICUBIC, fillcolor=200)
        a = np.asarray(im).astype(np.float32)
        grad = np.linspace(0.75, 1.0, w)[None, :] * np.linspace(1.0, 0.85, h)[:, None]
        a = a * grad + 15
        return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))
    raise ValueError(kind)


def _perspective_coeffs(src: list[tuple[int, int]], dst: list[tuple[int, int]]) -> list[float]:
    m = []
    for (x, y), (u, v) in zip(dst, src):
        m.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        m.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    b = np.array(src).reshape(8)
    return list(np.linalg.solve(np.array(m, dtype=float), b))


def generate(n: int, seed: int = SEED, corpus: Path = CORPUS) -> Path:
    rng = random.Random(seed)
    corpus.mkdir(parents=True, exist_ok=True)
    manifest = []
    for i in range(n):
        doc = make_document(rng, i)
        font = FONT_CANDIDATES[i % len(FONT_CANDIDATES)]
        page = render_page(doc["lines"], font)
        for kind in DEGRADATIONS:
            img = degrade(page, kind, rng)
            as_pdf = i % 2 == 0
            ext = "pdf" if as_pdf else ("jpg" if kind in {"jpeg", "photo"} else "png")
            path = corpus / f"{doc['doc_id']}-{kind}.{ext}"
            if as_pdf:
                img.convert("RGB").save(path, format="PDF", resolution=200 if kind != "low_res" else 100)
            elif ext == "jpg":
                img.convert("RGB").save(path, format="JPEG", quality=90 if kind == "photo" else 18)
            else:
                img.save(path, format="PNG")
            manifest.append({"file": path.name, "doc_id": doc["doc_id"], "degradation": kind, "font": font,
                             "format": ext, "text": "\n".join(doc["lines"]), "fields": doc["fields"]})
    out = corpus / "manifest.json"
    out.write_text(json.dumps({"seed": seed, "n_documents": n, "degradations": DEGRADATIONS, "pages": manifest},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    return out


# --- metrics ---------------------------------------------------------------------
def levenshtein(a: list[str] | str, b: list[str] | str) -> int:
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"\s+", " ", text).strip()


def text_metrics(ref: str, hyp: str) -> dict[str, float]:
    r, h = _norm(ref), _norm(hyp)
    r_ns, h_ns = r.replace(" ", ""), h.replace(" ", "")
    rw, hw = r.split(), h.split()
    return {"cer": levenshtein(r, h) / max(1, len(r)),
            "cer_no_space": levenshtein(r_ns, h_ns) / max(1, len(r_ns)),
            "wer": levenshtein(rw, hw) / max(1, len(rw))}


def _fold(s: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower())


def field_scores(truth: dict[str, Any], fields: Any) -> dict[str, bool]:
    got = {k: v.value for k, v in fields.fields.items()} if fields is not None else {}
    total = got.get("total_amount") or {}
    return {
        "document_reference": got.get("document_reference") == truth["document_reference"],
        "estimate_date": got.get("estimate_date") == truth["estimate_date"],
        "total_ttc": total.get("tax_basis") == "TTC" and abs(float(total.get("amount", -1)) - truth["total_ttc"]) < 0.01,
        # vehicle compared space/accent-insensitively: OCR drops spaces, the model name is what matters
        "vehicle": _fold(str(got.get("vehicle", ""))) == _fold(truth["vehicle"]),
    }


def _p95(xs: list[float]) -> float:
    return float(np.percentile(xs, 95)) if xs else 0.0


def run(with_openai: bool, limit: int | None, corpus: Path = CORPUS, tag: str = "") -> dict[str, Any]:
    from backend.multimodal.contracts import ClaimFile, Usage
    from backend.multimodal.document.agent import analyze_document
    from backend.multimodal.ocr import engines

    manifest = json.loads((corpus / "manifest.json").read_text(encoding="utf-8"))
    pages = manifest["pages"][: limit or None]
    if not with_openai:  # OCR-only: the LLM fallback must not run
        os.environ["OPENAI_MODEL_DOCUMENT"] = ""
    engines._rapidocr()  # model load outside the timed loop (reported separately)
    rows = []
    for p in pages:
        usage = Usage()
        f = ClaimFile(file_id=p["file"], path=corpus / p["file"], declared_type="pdf" if p["format"] == "pdf" else "image",
                      original_name=p["file"])
        t0 = time.perf_counter()
        fields, engine, errors, art = analyze_document(f, usage)
        latency = (time.perf_counter() - t0) * 1000
        tm = text_metrics(p["text"], art.get("text", ""))
        rows.append({"file": p["file"], "doc_id": p["doc_id"], "degradation": p["degradation"], "format": p["format"],
                     "engine": engine, "latency_ms": round(latency, 1), **{k: round(v, 4) for k, v in tm.items()},
                     "ocr_confidence": art.get("ocr_mean_confidence"), "fields_ok": field_scores(p["fields"], fields),
                     "errors": [e.code for e in errors], "llm_calls": usage.llm_calls,
                     "prompt_tokens": usage.prompt_tokens, "completion_tokens": usage.completion_tokens,
                     "cost_usd": usage.cost_usd if usage.llm_calls else 0.0})
        print(f"{p['file']:<28} {engine:<26} CER={tm['cer']:.3f} WER={tm['wer']:.3f} "
              f"fields={sum(rows[-1]['fields_ok'].values())}/4 {latency:.0f} ms")

    def summarize(rs: list[dict[str, Any]]) -> dict[str, Any]:
        lat = [r["latency_ms"] for r in rs]
        costs = [r["cost_usd"] for r in rs]
        return {
            "pages": len(rs),
            "cer_mean": round(statistics.mean(r["cer"] for r in rs), 4),
            "cer_no_space_mean": round(statistics.mean(r["cer_no_space"] for r in rs), 4),
            "wer_mean": round(statistics.mean(r["wer"] for r in rs), 4),
            "field_accuracy": {k: round(sum(r["fields_ok"][k] for r in rs) / len(rs), 4)
                               for k in ("document_reference", "estimate_date", "total_ttc", "vehicle")},
            "all_fields_ok_rate": round(sum(all(r["fields_ok"].values()) for r in rs) / len(rs), 4),
            "latency_ms_mean": round(statistics.mean(lat), 1),
            "latency_ms_p95": round(_p95(lat), 1),
            "llm_calls": sum(r["llm_calls"] for r in rs),
            "cost_usd_total": None if any(c is None for c in costs) else round(sum(costs), 6),
        }

    report = {
        "benchmark": "ocr-router", "mode": "router+openai" if with_openai else "ocr-only",
        "engine": "rapidocr-onnxruntime (PP-OCRv4 ch det/rec, ONNX, CPU)",
        "openai_model": getenv("OPENAI_MODEL_DOCUMENT") or None,
        "corpus": {"seed": manifest["seed"], "documents": manifest["n_documents"], "pages": len(pages),
                   "synthetic": True, "personal_data": False},
        "machine": {"cpu_count": os.cpu_count()},
        "overall": summarize(rows),
        "by_degradation": {k: summarize([r for r in rows if r["degradation"] == k])
                           for k in DEGRADATIONS if any(r["degradation"] == k for r in rows)},
        "by_format": {k: summarize([r for r in rows if r["format"] == k])
                      for k in sorted({r["format"] for r in rows})},
        "pages": rows,
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    name = ("ocr_benchmark_openai" if with_openai else "ocr_benchmark") + (f"_{tag}" if tag else "") + ".json"
    (RESULTS / name).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("mode", "overall")}, ensure_ascii=False, indent=1))
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--n", type=int, default=20)
    g.add_argument("--heldout", action="store_true", help="other seed, other folder: never used to tune")
    r = sub.add_parser("run")
    r.add_argument("--with-openai", action="store_true")
    r.add_argument("--limit", type=int)
    r.add_argument("--heldout", action="store_true")
    args = ap.parse_args()
    if args.cmd == "generate":
        print(generate(args.n, HELDOUT_SEED, HELDOUT) if args.heldout else generate(args.n))
    else:
        run(args.with_openai, args.limit, *((HELDOUT, "heldout") if args.heldout else (CORPUS, "")))


if __name__ == "__main__":
    main()
