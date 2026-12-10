"""Document perturbations (PROTOCOL section 3.2): the quote of a covered collision as a PDF, a scan or a broken file.

Builds a separate split, ``docpert``, so the dev split and its random stream stay unchanged. Each case starts from a
fresh ``covered_collision`` draft (eval/generator/generate.py) and replaces its ``documents/quote.txt`` with:

    pdf_text       text-layer PDF of the same lines              covered / automatic, C-01 C-05
    scan_200dpi    image-only PDF, 200 DPI, slight skew + noise  covered / automatic, C-01 C-05
    scan_45dpi     the same scan at 45 DPI                       undetermined / human_review, C-03
    truncated_pdf  first 60 % of the text-layer PDF              undetermined / human_review, C-03, low_quality

The labels are fixed here before any run (decision of 2026-12-10, generated after the ``rules-freeze`` tag). A 45 DPI
scan is below what a claims handler would accept, so the policy asks for a readable copy: human review. The truncated
file cannot be opened, like the corrupted photo of section 3.2, hence ``low_quality``. ``expected_fields`` keep the
values printed on the document, so an unread field counts as an extraction miss.

PDF rendering reuses data/fixtures/build_fixtures.py (needs the "fixtures" and "ocr" extras). Report only: the split
is never used to tune rules or thresholds. Case files are not committed (about 3 MB of scans); regenerate them with

    python -m eval.doc_perturbations --seed 20261211 --draws 6 --out eval/splits/docpert
    python -m eval.run_eval --claims eval/splits/docpert --out results/eval/docpert
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from datetime import UTC, datetime
from pathlib import Path
from random import Random

from eval.generator.generate import KIT_POLICIES, ROOT, Draft, make_label, s_covered_collision

GENERATOR_VERSION = "docpert-1"
FIXTURES = ROOT / "data" / "fixtures" / "build_fixtures.py"
QUOTE = "documents/quote.txt"


def _fixtures():
    spec = importlib.util.spec_from_file_location("build_fixtures", FIXTURES)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _lines(d: Draft) -> list[str]:
    text = next(b for r, b in d.files if r == QUOTE).decode("utf-8")
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def _swap(d: Draft, name: str, data: bytes) -> None:
    d.files = [(f"documents/{name}", data) if r == QUOTE else (r, b) for r, b in d.files]


def _review_label(d: Draft, perturbation: str, errors=()) -> dict:
    return make_label(d.label["claim_id"], "undetermined", "human_review", "unknown", ["C-03"], errors=errors,
                      scenario="covered_collision", perturbation=perturbation, fields=d.label["expected_fields"])


def perturb(d: Draft, kind: str, fx) -> Draft:
    pdf = fx.text_pdf(_lines(d))
    if kind == "pdf_text":
        _swap(d, "quote.pdf", pdf)
        d.label = {**d.label, "perturbation": kind}
    elif kind == "scan_200dpi":
        _swap(d, "quote-scan.pdf", fx.scan(pdf, fx.SCAN_DPI))
        d.label = {**d.label, "perturbation": kind}
    elif kind == "scan_45dpi":
        _swap(d, "quote-scan.pdf", fx.scan(pdf, fx.LOW_DPI))
        d.label = _review_label(d, kind)
    elif kind == "truncated_pdf":
        _swap(d, "quote.pdf", pdf[: int(len(pdf) * fx.TRUNCATE_RATIO)])
        d.label = _review_label(d, kind, errors=["low_quality"])
    else:
        raise ValueError(kind)
    return d


KINDS = ("pdf_text", "scan_200dpi", "scan_45dpi", "truncated_pdf")


def build(seed: int, draws: int) -> list[Draft]:
    fx = _fixtures()
    rng = Random(seed)
    policies = json.loads(KIT_POLICIES.read_text(encoding="utf-8"))
    drafts, n = [], 0
    for kind in KINDS:
        for _ in range(draws):
            n += 1
            drafts.append(perturb(s_covered_collision(rng, policies, f"DOC-{n:03d}"), kind, fx))
    return drafts


def write(out: Path, drafts: list[Draft], seed: int, draws: int) -> None:
    out.mkdir(parents=True, exist_ok=True)
    claims = []
    for d in drafts:
        cid = d.claim["claim_id"]
        attachments = []
        for rel, data in d.files:
            path = out / "files" / cid / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            attachments.append(f"files/{cid}/{rel}")
        claims.append({**d.claim, "attachments": attachments})
    (out / "claims.json").write_text(json.dumps(claims, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "labels.json").write_text(json.dumps([d.label for d in drafts], ensure_ascii=False, indent=2),
                                     encoding="utf-8")
    (out / "policies.json").write_text(KIT_POLICIES.read_text(encoding="utf-8"), encoding="utf-8")
    manifest = {"seed": seed, "generator_version": GENERATOR_VERSION,
                "created_at": datetime.now(UTC).isoformat(timespec="seconds"), "n_cases": len(drafts),
                "scenarios": {k: draws for k in KINDS}}
    (out / "MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Generate the document-perturbation split (docpert).")
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--draws", type=int, default=6, help="cases per perturbation")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    drafts = build(args.seed, args.draws)
    write(args.out, drafts, args.seed, args.draws)
    print(f"docpert: {len(drafts)} cases written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
