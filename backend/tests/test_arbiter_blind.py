"""Plan step 2 is done when "the arbiter runs with data/ hidden". The agents read the four claims' files first; then
every open of a file under data/ is made to fail, and the claims are decided again from the stored records alone.
The decisions must be the same, and no file may have been tried.

Skipped when Postgres is not reachable.
"""

from __future__ import annotations

import builtins
import io
import os
from pathlib import Path

import pytest

from conftest import DATASET, EXPECTED, REPO, fake_models, needs_postgres
from vericlaim.__main__ import differences
from vericlaim.config import get_settings
from vericlaim.db import new_session
from vericlaim.orchestrator import decide_claim, run_claim
from vericlaim.store import load_dataset

pytestmark = needs_postgres

DATA = REPO / "data"


def hide(monkeypatch, folder: Path) -> list[str]:
    """Make every open of a file under `folder` raise PermissionError. Returns the list of the paths that were tried,
    so a caller that catches the error is still seen.
    """
    tried: list[str] = []
    real_open, real_os_open = io.open, os.open

    def hidden(file) -> bool:
        if isinstance(file, int):  # an already open file descriptor
            return False
        name = os.fsdecode(file)
        return name.startswith("data/") or Path(name).resolve().is_relative_to(folder)

    def open_unless_hidden(file, *args, **kwargs):
        if hidden(file):
            tried.append(os.fsdecode(file))
            raise PermissionError(f"{folder.name}/ is hidden from the arbiter: {file}")
        return real_open(file, *args, **kwargs)

    def os_open_unless_hidden(path, *args, **kwargs):
        if hidden(path):
            tried.append(os.fsdecode(path))
            raise PermissionError(f"{folder.name}/ is hidden from the arbiter: {path}")
        return real_os_open(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", open_unless_hidden)
    monkeypatch.setattr(io, "open", open_unless_hidden)
    monkeypatch.setattr(os, "open", os_open_unless_hidden)
    return tried


def test_the_arbiter_decides_the_four_cases_with_data_hidden(client, monkeypatch):
    settings = get_settings()
    with new_session() as session:
        ids = [row.claim_id for row in load_dataset(session, settings)]
        models = fake_models()
        with_files = {claim_id: run_claim(session, claim_id, models, settings) for claim_id in ids}

    tried = hide(monkeypatch, DATA)
    with pytest.raises(PermissionError):  # the files really are out of reach
        (DATASET / "claims.json").read_text()
    with pytest.raises(PermissionError), open(DATA / "sample-claim" / "repair-estimate.txt", "rb"):
        pass
    tried.clear()

    with new_session() as session:
        blind = {claim_id: decide_claim(session, claim_id) for claim_id in ids}

    assert tried == []
    assert {claim_id: record.model_dump() for claim_id, record in blind.items()} == {
        claim_id: record.model_dump() for claim_id, record in with_files.items()}
    assert {claim_id: differences(blind[claim_id], expected) for claim_id, expected in EXPECTED.items()} == {
        claim_id: [] for claim_id in EXPECTED}
