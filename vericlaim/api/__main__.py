"""Launch the local review portal with `python -m vericlaim.api`."""

import argparse
from pathlib import Path

import uvicorn

from vericlaim.api.app import create_app


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the offline VeriClaim review portal.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--runs-dir", type=Path)
    args = parser.parse_args()
    uvicorn.run(create_app(runs_dir=args.runs_dir), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
