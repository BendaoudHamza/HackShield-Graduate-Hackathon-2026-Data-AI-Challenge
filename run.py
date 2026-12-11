"""Zero-friction standalone launcher for VeriClaim API + workbench UI."""

from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Optional

import uvicorn

_REPO_ROOT = Path(__file__).resolve().parent


def _wait_and_open_browser(host: str, port: int) -> None:
    url = f"http://{host}:{port}"
    for _ in range(50):
        try:
            with socket.create_connection((host, port), timeout=0.3):
                webbrowser.open(url)
                return
        except OSError:
            time.sleep(0.15)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Launch VeriClaim server and UI.")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Force deterministic offline mode (sets VERICLAIM_OFFLINE=1).",
    )
    parser.add_argument(
        "--pull",
        action="store_true",
        help="Pull missing configured Ollama models before launching.",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the web browser.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port for uvicorn (default: 8000).",
    )
    args = parser.parse_args(argv)

    if args.offline:
        os.environ["VERICLAIM_OFFLINE"] = "1"

    if str(_REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(_REPO_ROOT))
    from backend.bootstrap import run_bootstrap

    run_bootstrap(pull=(args.pull and not args.offline), seed=True)

    if not args.no_browser:
        threading.Thread(
            target=_wait_and_open_browser,
            args=("127.0.0.1", args.port),
            daemon=True,
        ).start()

    uvicorn.run("backend.main:app", host="127.0.0.1", port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
