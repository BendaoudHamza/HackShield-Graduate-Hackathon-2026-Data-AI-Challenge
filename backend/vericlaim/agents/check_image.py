"""Command-line check of the image agent on local photos.

``python -m vericlaim.agents.check_image photo1.jpg photo2.jpg [--weights models/x.pt]``

Prints one JSON evidence per line, then the error states. Exit code 0 when at least one
evidence was produced (a detection or a ``no-damage`` fact), else 1.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections.abc import Sequence
from pathlib import Path

from vericlaim.agents.classifier import classify_file
from vericlaim.agents.image import run_image_agent


def main(argv: Sequence[str] | None = None) -> int:
    """Run the image agent on the given photos and print what it produced."""
    parser = argparse.ArgumentParser(description="Run the image agent on local photos.")
    parser.add_argument("photos", nargs="+", type=Path)
    parser.add_argument("--weights", type=Path, default=None, help="default: YOLO_WEIGHTS_PATH")
    args = parser.parse_args(argv)

    files = [classify_file(path, path.name) for path in args.photos]
    output = asyncio.run(run_image_agent(files, weights_path=args.weights))
    for evidence in output.evidences:
        print(json.dumps(evidence.model_dump(mode="json"), ensure_ascii=False))
    for error in output.errors:
        print(f"[{error.state}] {error.message}")
    if not output.evidences and not output.errors:
        print("no damage photo among the files")
    return 0 if output.evidences else 1


if __name__ == "__main__":
    raise SystemExit(main())
