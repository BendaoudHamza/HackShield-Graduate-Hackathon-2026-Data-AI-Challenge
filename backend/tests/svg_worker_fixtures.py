"""Small importable process targets used by renderer lifecycle tests."""

import os
from pathlib import Path
import time
from typing import Any


def worker_failure(status_connection: Any, *_args: Any) -> None:
    status_connection.send("render_failed")
    status_connection.close()


def worker_crash(*_args: Any) -> None:
    os._exit(17)


def worker_invalid_png(
    status_connection: Any, _svg: bytes, _width: int, _height: int, output_path: str
) -> None:
    Path(output_path).write_bytes(b"not a PNG")
    status_connection.send("ok")
    status_connection.close()


def worker_slow_with_markers(
    status_connection: Any, _svg: bytes, _width: int, _height: int, output_path: str
) -> None:
    marker = Path(f"{output_path}.worker")
    marker.write_text(str(os.getpid()), encoding="ascii")
    time.sleep(20)
    Path(f"{output_path}.finished").write_text("finished", encoding="ascii")
    status_connection.send("ok")
    status_connection.close()


def worker_too_large(
    status_connection: Any, _svg: bytes, _width: int, _height: int, output_path: str
) -> None:
    Path(output_path).write_bytes(b"x" * (8 * 1024 * 1024 + 1))
    status_connection.send("ok")
    status_connection.close()
