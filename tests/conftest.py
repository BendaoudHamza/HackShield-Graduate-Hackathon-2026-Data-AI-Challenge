"""Shared test fixtures."""

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def sample_claim_dir() -> Path:
    return REPO_ROOT / "data" / "sample-claim"


@pytest.fixture(scope="session")
def synthetic_dir() -> Path:
    return REPO_ROOT / "data" / "synthetic-dataset"
