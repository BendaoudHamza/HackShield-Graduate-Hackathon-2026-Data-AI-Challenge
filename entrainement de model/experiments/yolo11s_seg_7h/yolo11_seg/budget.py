"""Pilot-measured 7-hour GPU epoch budget calculator and crash-safe cumulative time tracker."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def compute_7h_epoch_budget(
    measured_epoch_seconds: float,
    *,
    target_gpu_hours: float = 7.0,
    overhead_reserve_minutes: float = 25.0,
    close_mosaic_ratio: float = 0.20,
    min_epochs: int = 45,
    max_epochs: int = 100,
) -> dict[str, Any]:
    """Calculate exact epoch budget & final non-mosaic phase from pilot timing telemetry."""
    if measured_epoch_seconds <= 0:
        raise ValueError("measured_epoch_seconds must be > 0.")

    total_budget_sec = float(target_gpu_hours) * 3600.0
    reserve_sec = float(overhead_reserve_minutes) * 60.0
    net_train_sec = max(3600.0, total_budget_sec - reserve_sec)

    raw_epochs = int(net_train_sec // float(measured_epoch_seconds))
    calculated_epochs = max(int(min_epochs), min(int(max_epochs), raw_epochs))
    close_mosaic_epochs = max(8, min(20, int(round(calculated_epochs * float(close_mosaic_ratio)))))

    projected_train_hours = (calculated_epochs * float(measured_epoch_seconds)) / 3600.0
    projected_total_hours = (
        calculated_epochs * float(measured_epoch_seconds) + reserve_sec
    ) / 3600.0
    estimated_sessions_t4_free = max(1, int((projected_total_hours + 3.2) // 3.5))

    return {
        "target_gpu_hours": round(float(target_gpu_hours), 2),
        "overhead_reserve_minutes": round(float(overhead_reserve_minutes), 1),
        "measured_epoch_seconds": round(float(measured_epoch_seconds), 2),
        "measured_epoch_minutes": round(float(measured_epoch_seconds) / 60.0, 2),
        "raw_unclamped_epochs": raw_epochs,
        "calculated_epochs": calculated_epochs,
        "close_mosaic_epochs": close_mosaic_epochs,
        "mosaic_active_epochs": calculated_epochs - close_mosaic_epochs,
        "projected_net_training_hours": round(projected_train_hours, 2),
        "projected_total_hours_with_overhead": round(projected_total_hours, 2),
        "estimated_colab_sessions": estimated_sessions_t4_free,
    }


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    """Write JSON atomically via temp file + os.replace to protect Google Drive state."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp, target)


class CumulativeBudgetTracker:
    """Tracks cumulative GPU training time and completed epochs across Colab disconnects."""

    def __init__(self, state_path: Path, *, target_gpu_hours: float = 7.0) -> None:
        self.state_path = Path(state_path)
        self.target_gpu_hours = float(target_gpu_hours)
        if self.state_path.exists():
            self.state: dict[str, Any] = json.loads(self.state_path.read_text(encoding="utf-8"))
        else:
            self.state = {
                "target_gpu_hours": self.target_gpu_hours,
                "target_gpu_seconds": self.target_gpu_hours * 3600.0,
                "cumulative_gpu_seconds": 0.0,
                "epochs_completed": 0,
                "planned_epochs": 0,
                "best_val_mask_map50": 0.0,
                "best_val_box_map50": 0.0,
                "epoch_log": [],
            }

    def start_run(self, *, planned_epochs: int, resume: bool) -> None:
        self.state["planned_epochs"] = int(planned_epochs)
        self.state["last_session_started_at"] = datetime.now(UTC).isoformat()
        self.state["last_mode"] = "resume" if resume else "fresh"
        atomic_write_json(self.state_path, self.state)

    def record_epoch(
        self,
        *,
        epoch: int,
        epoch_seconds: float,
        val_box_map50: float,
        val_mask_map50: float,
    ) -> dict[str, Any]:
        # Guard against duplicate recording if resuming exact same epoch
        logged = {int(row["epoch"]) for row in self.state.get("epoch_log", [])}
        if epoch not in logged:
            self.state["cumulative_gpu_seconds"] = round(
                float(self.state.get("cumulative_gpu_seconds", 0.0)) + float(epoch_seconds), 2
            )
            self.state["epochs_completed"] = max(int(self.state.get("epochs_completed", 0)), epoch)
            self.state["best_val_box_map50"] = round(
                max(float(self.state.get("best_val_box_map50", 0.0)), float(val_box_map50)), 4
            )
            self.state["best_val_mask_map50"] = round(
                max(float(self.state.get("best_val_mask_map50", 0.0)), float(val_mask_map50)), 4
            )
            self.state["epoch_log"].append(
                {
                    "epoch": epoch,
                    "epoch_seconds": round(float(epoch_seconds), 2),
                    "cumulative_hours": round(self.state["cumulative_gpu_seconds"] / 3600.0, 3),
                    "val_box_map50": round(float(val_box_map50), 4),
                    "val_mask_map50": round(float(val_mask_map50), 4),
                    "recorded_at": datetime.now(UTC).isoformat(),
                }
            )
            atomic_write_json(self.state_path, self.state)
        return self.state

    @property
    def cumulative_hours(self) -> float:
        return round(float(self.state.get("cumulative_gpu_seconds", 0.0)) / 3600.0, 3)
