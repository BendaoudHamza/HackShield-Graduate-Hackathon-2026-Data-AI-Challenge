"""Write processing outputs under ``runs/<claim_id>/`` (gitignored).

* ``evidence-store.json``: the validated EvidenceStore (only when there is one);
* ``result.json``: the processing result, step log included;
* ``decision.json`` or ``decision.rejected.json``: the adjudicator's validated
  decision, or the decision the citation validator refused (``save_decision``);
* ``letter.md``: the draft decision letter rendered from the validated decision
  (``vericlaim.letter``); never written for a rejected decision.

Files are written atomically (temporary file, then rename). A run never leaves
an older output next to its own: with no valid store, the earlier store and
decision files are removed; with a store but no decision (analysis off or
failed), the earlier decision and letter files are removed.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vericlaim.letter import render_letter
from vericlaim.models.decision import Decision, RejectedDecision
from vericlaim.models.processing import ProcessingResult, StepRecord, StepStatus

STORE_FILE = "evidence-store.json"
RESULT_FILE = "result.json"
DECISION_FILE = "decision.json"
REJECTED_DECISION_FILE = "decision.rejected.json"
LETTER_FILE = "letter.md"
STEP_OUTPUT = "output_persistence"


class OutputError(OSError):
    """Outputs could not be written."""


@dataclass(frozen=True)
class OutputPaths:
    directory: Path
    result: Path
    evidence_store: Path | None
    decision: Path | None = None  # decision.json or decision.rejected.json, when the run produced one
    letter: Path | None = None  # letter.md, only next to a validated decision.json


def output_dir_name(result: ProcessingResult) -> str:
    """A safe folder name: the claim id with unsafe characters replaced, or a stable fallback."""
    name = re.sub(r"[^A-Za-z0-9._-]", "_", result.claim_id or "").strip("._")
    if not name:
        digest = hashlib.sha1(result.source_ref.encode("utf-8")).hexdigest()[:8]
        name = f"unidentified-{digest}"
    return name


def _write_json(path: Path, data: Any) -> None:
    _write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def _write_text(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def save_result(result: ProcessingResult, runs_dir: str | Path, *, dir_name: str | None = None) -> OutputPaths:
    """Write one claim's outputs. Records an ``output_persistence`` step on ``result``.

    Raises ``OutputError`` if a file cannot be written (``result.json`` is still
    attempted when only the store failed).
    """
    runs_dir = Path(runs_dir).resolve()
    directory = (runs_dir / (dir_name or output_dir_name(result))).resolve()
    if directory.parent != runs_dir:
        raise OutputError(f"refusing to write outside {runs_dir}: {directory}")

    start = time.perf_counter()
    store_path: Path | None = None
    decision_path: Path | None = None
    letter_path: Path | None = None
    failure: str | None = None
    try:
        directory.mkdir(parents=True, exist_ok=True)
        if result.evidence_store is not None:
            store_path = directory / STORE_FILE
            _write_json(store_path, result.evidence_store.to_json_dict())
        record = result.decision or result.rejected_decision
        if store_path is not None and record is not None:
            decision_path = save_decision(record, directory)
            letter_path = directory / LETTER_FILE if isinstance(record, Decision) else None
        else:
            stale = (DECISION_FILE, REJECTED_DECISION_FILE, LETTER_FILE) + (() if store_path else (STORE_FILE,))
            for filename in stale:
                (directory / filename).unlink(missing_ok=True)
    except OSError as exc:
        failure = f"{type(exc).__name__}: {exc}"

    result.steps.append(StepRecord(
        name=STEP_OUTPUT, status=StepStatus.FAILED if failure else StepStatus.OK,
        duration_ms=round((time.perf_counter() - start) * 1000, 3),
        message=failure or f"{directory.name}/{STORE_FILE if store_path else '(no valid store)'}"
                           + (f" + {decision_path.name}" if decision_path else ""),
    ))
    try:
        _write_json(directory / RESULT_FILE, result.to_json_dict())
    except OSError as exc:
        raise OutputError(f"cannot write {directory / RESULT_FILE}: {exc}") from exc
    if failure:
        raise OutputError(f"cannot write outputs in {directory}: {failure}")
    return OutputPaths(directory=directory, result=directory / RESULT_FILE, evidence_store=store_path,
                       decision=decision_path, letter=letter_path)


def save_decision(record: Decision | RejectedDecision, directory: str | Path) -> Path:
    """Write ``decision.json`` + ``letter.md`` (validated) or ``decision.rejected.json`` (``citation_invalid``).

    The other files are removed, so a folder never shows a stale decision or
    letter next to a newer rejection, or the reverse. Raises ``OutputError``.
    """
    directory = Path(directory)
    accepted = isinstance(record, Decision)
    target = directory / (DECISION_FILE if accepted else REJECTED_DECISION_FILE)
    stale = directory / (REJECTED_DECISION_FILE if accepted else DECISION_FILE)
    try:
        directory.mkdir(parents=True, exist_ok=True)
        _write_json(target, record.model_dump(mode="json", exclude_none=True))
        if accepted:
            _write_text(directory / LETTER_FILE, render_letter(record))
        else:
            (directory / LETTER_FILE).unlink(missing_ok=True)
        stale.unlink(missing_ok=True)
    except OSError as exc:
        raise OutputError(f"cannot write {target}: {exc}") from exc
    return target


def save_results(results: Iterable[ProcessingResult], runs_dir: str | Path) -> list[OutputPaths | OutputError]:
    """Write several results; two claims with the same id get distinct folders (``-2``, ``-3``...).

    Returns, per result, its paths or the ``OutputError`` (one failure never stops the others).
    """
    allocated: set[str] = set()
    outputs: list[OutputPaths | OutputError] = []
    for result in results:
        base = output_dir_name(result)
        name = base
        suffix = 2
        while name in allocated:
            name = f"{base}-{suffix}"
            suffix += 1
        allocated.add(name)
        try:
            outputs.append(save_result(result, runs_dir, dir_name=name))
        except OutputError as exc:
            outputs.append(exc)
    return outputs
