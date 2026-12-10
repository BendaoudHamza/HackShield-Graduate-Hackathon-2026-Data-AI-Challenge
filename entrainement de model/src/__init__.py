"""Self-contained VehiDE object detection training workspace for Nexora AI / VeriClaim."""

from __future__ import annotations

from pathlib import Path

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]

__all__ = ["WORKSPACE_ROOT"]
