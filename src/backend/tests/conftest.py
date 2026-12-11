"""Shared fixtures. Starter files under contracts/ and data/ are read, never written."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]  # repository root, three folders above this file


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return ROOT


@pytest.fixture(scope="session")
def official_schema() -> dict[str, Any]:
    return json.loads((ROOT / "contracts" / "evidence-store.schema.json").read_text("utf-8"))


@pytest.fixture
def sample_store() -> dict[str, Any]:
    """The official expected EvidenceStore of the demo claim. A fresh copy per test."""
    path = ROOT / "data" / "sample-claim" / "expected-evidence-store.json"
    return json.loads(path.read_text("utf-8"))
