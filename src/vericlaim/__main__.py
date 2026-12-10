"""Command-line entry point."""

from __future__ import annotations

import argparse

from vericlaim import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vericlaim",
        description="Automobile claim triage with explainable, traceable decisions.",
    )
    parser.add_argument("--version", action="version", version=f"vericlaim {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    parser.parse_args(argv)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
