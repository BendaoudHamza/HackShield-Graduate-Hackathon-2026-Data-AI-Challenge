"""Command line.

  python -m vericlaim.cli run CLM-SYN-001            # one synthetic case
  python -m vericlaim.cli run-all                     # the 4 official cases -> results/
  python -m vericlaim.cli classify path/to/devis.pdf  # local document classifier
  python -m vericlaim.cli photos --front f.jpg --rear r.jpg --left l.jpg --right d.jpg --top t.jpg
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import ROOT, SYNTHETIC_DIR


def _claims() -> dict[str, dict]:
    return {c["claim_id"]: c for c in json.loads((SYNTHETIC_DIR / "claims.json").read_text(encoding="utf-8"))}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="vericlaim")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("claim_id")
    r.add_argument("--full", action="store_true", help="print the whole result (store, timings...)")
    sub.add_parser("run-all")
    c = sub.add_parser("classify")
    c.add_argument("files", nargs="+")
    p = sub.add_parser("photos")
    for v in ("front", "rear", "left", "right", "top"):
        p.add_argument(f"--{v}")
    p.add_argument("--annotate", default=str(ROOT / "var" / "annotated"))
    a = ap.parse_args(argv)

    if a.cmd == "classify":
        from .doc_classifier import get_service

        svc = get_service()
        st = svc.status()
        print(json.dumps({"model": st}, indent=2, ensure_ascii=False, default=str))
        for f in a.files:
            print(json.dumps({"file": f, **svc.classify_file(f).to_dict()}, indent=2, ensure_ascii=False))
        return 0

    if a.cmd == "photos":
        from .vision import color_outliers, get_analyzer

        an = get_analyzer()
        res = [an.analyze(Path(getattr(a, v)), v, Path(a.annotate)) for v in ("front", "rear", "left", "right", "top")
               if getattr(a, v)]
        print(json.dumps({"views": [r.to_dict() for r in res], "vehicle_color_outliers": color_outliers(res)},
                         indent=2, ensure_ascii=False, default=str))
        return 0

    from .pipeline import Pipeline, compact_decision
    from .storage import CaseStore

    pipe = Pipeline(case_store=CaseStore())
    claims = _claims()
    ids = list(claims) if a.cmd == "run-all" else [a.claim_id]
    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    for cid in ids:
        if cid not in claims:
            print(f"unknown claim {cid}", file=sys.stderr)
            return 2
        res = pipe.run(claims[cid], SYNTHETIC_DIR)
        (out_dir / f"{cid}.full.json").write_text(json.dumps(res, indent=2, ensure_ascii=False, default=str), "utf-8")
        if res.get("report_pdf"):
            import shutil
            shutil.copy(res["report_pdf"], out_dir / f"{cid}.pdf")
        print(json.dumps(res if getattr(a, "full", False) else compact_decision(res), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
