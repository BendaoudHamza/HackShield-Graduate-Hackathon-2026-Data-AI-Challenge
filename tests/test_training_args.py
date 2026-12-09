"""Training script arguments, tested without importing ultralytics or touching the GPU."""

import subprocess
import sys
from pathlib import Path

import pytest

from training import eval_yolo, train_yolo


def test_importing_training_scripts_does_not_load_ultralytics() -> None:
    # fresh interpreter: other tests (vision, the app warm-up) legitimately import ultralytics
    code = "import sys; from training import eval_yolo, train_yolo; sys.exit('ultralytics' in sys.modules)"
    root = Path(__file__).resolve().parents[1]
    assert subprocess.run([sys.executable, "-c", code], cwd=root, check=False).returncode == 0


def test_train_imgsz_default_and_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["train_yolo.py"])
    assert train_yolo.parse_args().imgsz == 640
    monkeypatch.setattr(sys, "argv", ["train_yolo.py", "--imgsz", "512"])
    assert train_yolo.parse_args().imgsz == 512


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("task: detect\nimgsz: 512\nbatch: 16\n", 512),
        ("imgsz:\n- 704\n- 704\n", 704),
        ("imgsz: [768, 768]\n", 768),
    ],
)
def test_eval_reads_imgsz_from_args_yaml(tmp_path: Path, content: str, expected: int) -> None:
    (tmp_path / "args.yaml").write_text(content, encoding="utf-8")
    assert eval_yolo.read_run_imgsz(tmp_path) == expected


def test_eval_imgsz_falls_back_without_args_yaml(tmp_path: Path) -> None:
    assert eval_yolo.read_run_imgsz(tmp_path) == eval_yolo.DEFAULT_IMGSZ
