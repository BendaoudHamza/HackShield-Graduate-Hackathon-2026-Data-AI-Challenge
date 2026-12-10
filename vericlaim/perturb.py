"""Controlled perturbations of one claim (issue #6).

``perturb_claim`` copies a claim's attachments into a temporary workspace,
applies the requested perturbations to a copy there (the original files are
never modified), and runs the full pipeline on both the unchanged claim
(baseline) and the perturbed one, so the effect of each change can be shown
side by side with the ``ARCHITECTURE.md`` error states it raises.

Perturbations (applied in this order: drop, swap, corrupt, shift, inject):

* ``drop``: ``estimate`` (document attachments) or ``photo`` (image attachments);
* ``swap_estimate``: ``backdated`` / ``normal`` team fixture PDF replaces the estimate;
* ``swap_image``: ``front-bumper`` / ``left-side`` / ``rear-view`` sample SVG replaces the photo(s);
* ``corrupt``: ``estimate`` (truncated PDF) or ``photo`` (malformed SVG);
* ``shift_date``: move the incident date by ``+8d`` / ``-3d``, or set an ISO date;
* ``inject_citation``: after the decision, add a ``fabricated`` id (``ev-fake-999``)
  or an ``irrelevant`` real id to its citations; the citation validator must
  reject it (``citation_invalid``).

Attachments are only copied from inside ``allowed_root`` (the intake rule); an
unsafe reference is left as is, and intake reports it.
"""

from __future__ import annotations

import copy
import re
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from vericlaim.adjudicator import check_decision
from vericlaim.config import DATA_DIR
from vericlaim.intake.attachments import resolve_reference
from vericlaim.models.decision import ErrorState
from vericlaim.models.processing import (
    DecisionStatus,
    ProcessingIssue,
    ProcessingResult,
    ProcessingStatus,
    StepRecord,
    StepStatus,
)
from vericlaim.pipeline.orchestrator import Orchestrator

IMAGE_EXTENSIONS = {".svg", ".png", ".jpg", ".jpeg"}
DOCUMENT_EXTENSIONS = {".pdf", ".txt"}
FIXTURES_DIR = DATA_DIR / "team-fixtures"
SAMPLE_DIR = DATA_DIR / "sample-claim"
ESTIMATE_SWAPS = {"backdated": FIXTURES_DIR / "repair-estimate-backdated.pdf",
                  "normal": FIXTURES_DIR / "repair-estimate.pdf"}
IMAGE_SWAPS = {"front-bumper": SAMPLE_DIR / "damage-front-bumper.svg",
               "left-side": SAMPLE_DIR / "damage-left-side.svg",
               "rear-view": SAMPLE_DIR / "damage-rear-view.svg"}
CORRUPT_CONTENT = {
    "estimate": (".pdf", b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R"),  # truncated PDF
    "photo": (".svg", b'<svg xmlns="http://www.w3.org/2000/svg"><title>damage</title><rect'),  # malformed XML
}
TARGETS = ("estimate", "photo")
INJECTIONS = ("fabricated", "irrelevant")
FABRICATED_ID = "ev-fake-999"
STEP_INJECTION = "citation_injection"
_SHIFT = re.compile(r"([+-])(\d+)d")


class PerturbationError(ValueError):
    """The perturbation request is invalid (unknown target, bad date shift...)."""


@dataclass(frozen=True)
class Perturbation:
    drop: tuple[str, ...] = ()
    shift_date: str | None = None
    corrupt: tuple[str, ...] = ()
    swap_estimate: str | None = None
    swap_image: str | None = None
    inject_citation: str | None = None

    def __post_init__(self) -> None:
        for name, values, allowed in (("drop", self.drop, TARGETS), ("corrupt", self.corrupt, TARGETS)):
            unknown = [v for v in values if v not in allowed]
            if unknown:
                raise PerturbationError(f"--{name} accepts {' / '.join(allowed)}, not {', '.join(unknown)}")
        for name, value, allowed in (("swap-estimate", self.swap_estimate, ESTIMATE_SWAPS),
                                     ("swap-image", self.swap_image, IMAGE_SWAPS),
                                     ("inject-fake-citation", self.inject_citation, INJECTIONS)):
            if value is not None and value not in allowed:
                raise PerturbationError(f"--{name} accepts {' / '.join(allowed)}, not {value!r}")
        if self.shift_date is not None:
            shift_incident_date("2026-01-01", self.shift_date)  # validates the format

    @property
    def empty(self) -> bool:
        return not (self.drop or self.shift_date or self.corrupt or self.swap_estimate or self.swap_image
                    or self.inject_citation)


def shift_incident_date(value: str, shift: str) -> str:
    """``+8d`` / ``-3d`` moves the date; an ISO date replaces it."""
    if match := _SHIFT.fullmatch(shift.strip()):
        days = int(match[2]) * (1 if match[1] == "+" else -1)
        try:
            return (date.fromisoformat(value) + timedelta(days=days)).isoformat()
        except (TypeError, ValueError) as exc:
            raise PerturbationError(f"the claim's incident date {value!r} is not an ISO date") from exc
    try:
        return date.fromisoformat(shift.strip()).isoformat()
    except ValueError:
        raise PerturbationError(f"--shift-date takes +Nd, -Nd or an ISO date, not {shift!r}") from None


@dataclass
class PerturbationRun:
    """Baseline and perturbed results for one claim, with what was changed."""

    claim_id: str | None
    applied: list[str]
    baseline: ProcessingResult
    perturbed: ProcessingResult
    injected_citation: str | None = None

    def kept_evidence(self) -> tuple[list[str], list[str]]:
        """Form and policy evidences of the baseline: (still in the perturbed store, lost)."""
        if self.baseline.evidence_store is None:
            return [], []
        base = [e.evidence_id for e in self.baseline.evidence_store.evidences
                if e.evidence_id.startswith(("ev-form-", "ev-policy-"))]
        after = self.perturbed.evidence_store.ids() if self.perturbed.evidence_store is not None else set()
        return [i for i in base if i in after], [i for i in base if i not in after]


# --- workspace ------------------------------------------------------------------------------------

@dataclass
class _Workspace:
    root: Path
    claim: dict[str, Any]
    entries: list[Any] = field(default_factory=list)  # attachment entries (str or {"path": ...})

    def path_of(self, entry: Any) -> str:
        return entry["path"] if isinstance(entry, dict) else entry

    def with_path(self, entry: Any, path: str) -> Any:
        return {**entry, "path": path} if isinstance(entry, dict) else path

    def kind(self, entry: Any) -> str | None:
        suffix = Path(self.path_of(entry)).suffix.lower()
        return "photo" if suffix in IMAGE_EXTENSIONS else "estimate" if suffix in DOCUMENT_EXTENSIONS else None

    def unique(self, name: str) -> str:
        stem, suffix, n = Path(name).stem, Path(name).suffix, 1
        candidate = name
        while (self.root / candidate).exists():
            n += 1
            candidate = f"{stem}-{n}{suffix}"
        return candidate

    def add_file(self, source: Path, name: str | None = None) -> str:
        target = self.unique(name or source.name)
        shutil.copyfile(source, self.root / target)
        return target

    def add_bytes(self, data: bytes, name: str) -> str:
        target = self.unique(name)
        (self.root / target).write_bytes(data)
        return target

    def finish(self) -> dict[str, Any]:
        claim = copy.deepcopy(self.claim)
        claim["attachments"] = list(self.entries)
        return claim


def _workspace(raw: dict[str, Any], base_dir: Path, allowed_root: Path, root: Path) -> _Workspace:
    root.mkdir(parents=True)
    space = _Workspace(root=root, claim=copy.deepcopy(raw))
    for entry in raw.get("attachments") or []:
        ref = space.path_of(entry) if isinstance(entry, (str, dict)) else None
        source = resolve_reference(ref, base_dir, allowed_root) if isinstance(ref, str) else None
        if source is not None and source.is_file():
            space.entries.append(space.with_path(entry, space.add_file(source)))
        else:
            space.entries.append(entry)  # unsafe or missing: intake reports it
    return space


def _apply(space: _Workspace, perturbation: Perturbation) -> list[str]:
    applied: list[str] = []
    for target in perturbation.drop:
        before = len(space.entries)
        space.entries = [e for e in space.entries if space.kind(e) != target]
        removed = before - len(space.entries)
        applied.append(f"drop {target}: {removed} attachment(s) removed" if removed else
                       f"drop {target}: no {target} attachment (no change)")

    for target, choice, sources in (("estimate", perturbation.swap_estimate, ESTIMATE_SWAPS),
                                    ("photo", perturbation.swap_image, IMAGE_SWAPS)):
        if choice is None:
            continue
        name = space.add_file(sources[choice])
        matching = [e for e in space.entries if space.kind(e) == target]
        if matching:
            space.entries = [space.with_path(e, name) if space.kind(e) == target else e for e in space.entries]
            # several photos swapped for one image: keep a single reference
            space.entries = list({space.path_of(e): e for e in space.entries}.values())
        else:
            space.entries.append(name)
        applied.append(f"swap {target}: {sources[choice].name} ({choice})"
                       + ("" if matching else f" added; the claim had no {target}"))

    for target in perturbation.corrupt:
        suffix, data = CORRUPT_CONTENT[target]
        matching = [e for e in space.entries if space.kind(e) == target]
        if not matching:
            applied.append(f"corrupt {target}: no {target} attachment (no change)")
            continue
        replaced = []
        for entry in matching:
            name = space.add_bytes(data, f"{Path(space.path_of(entry)).stem}-corrupt{suffix}")
            space.entries[space.entries.index(entry)] = space.with_path(entry, name)
            replaced.append(name)
        applied.append(f"corrupt {target}: {', '.join(replaced)}")

    if perturbation.shift_date is not None:
        incident = space.claim.get("incident")
        if not isinstance(incident, dict) or not isinstance(incident.get("date"), str):
            raise PerturbationError("the claim has no incident date to shift")
        before = incident["date"]
        incident["date"] = shift_incident_date(before, perturbation.shift_date)
        applied.append(f"shift incident date {perturbation.shift_date}: {before} -> {incident['date']}")
    return applied


# --- citation injection ---------------------------------------------------------------------------

def _irrelevant_id(result: ProcessingResult) -> str | None:
    """A real evidence id that supports none of the decision's statements."""
    cited = set(result.decision.citations)
    ids = [e.evidence_id for e in result.evidence_store.evidences if e.evidence_id not in cited]
    preferred = [i for i in ids if i == "ev-form-reported-by"]
    return (preferred or ids or [None])[0]


def inject_citation(result: ProcessingResult, kind: str) -> tuple[ProcessingResult, str | None, str]:
    """Add a fabricated or irrelevant citation to the decision and re-run the citation validator.

    Returns (updated result, injected id or None, note). A result without a
    decision is returned unchanged.
    """
    if kind not in INJECTIONS:
        raise PerturbationError(f"--inject-fake-citation accepts {' / '.join(INJECTIONS)}, not {kind!r}")
    if result.decision is None or result.evidence_store is None:
        return result, None, f"inject {kind} citation: no decision to tamper with (no change)"
    injected = FABRICATED_ID if kind == "fabricated" else _irrelevant_id(result)
    if injected is None:
        return result, None, f"inject {kind} citation: no uncited evidence in the store (no change)"
    tampered = result.decision.model_copy(update={"citations": [*result.decision.citations, injected]})
    outcome = check_decision(tampered, result.evidence_store)
    if outcome.accepted:  # the validator must never accept it; surface it if it does
        return result, injected, f"inject {kind} citation {injected}: NOT rejected by the citation validator"
    message = "; ".join(p.message for p in outcome.rejected.problems)
    updated = result.model_copy(update={
        "decision": None,
        "rejected_decision": outcome.rejected,
        "decision_status": DecisionStatus.CITATION_INVALID,
        "processing_status": ProcessingStatus.PARTIAL,
        "error_states": list(dict.fromkeys([*result.error_states, ErrorState.CITATION_INVALID])),
        "errors": [*result.errors, ProcessingIssue(source=STEP_INJECTION, code=ErrorState.CITATION_INVALID.value,
                                                   message=message)],
        "steps": [*result.steps, StepRecord(name=STEP_INJECTION, status=StepStatus.FAILED, duration_ms=0,
                                            message=f"{injected} injected; {message}")],
    })
    return updated, injected, f"inject {kind} citation: {injected}"


# --- entry point ----------------------------------------------------------------------------------

def perturb_claim(
    raw: dict[str, Any],
    base_dir: str | Path,
    perturbation: Perturbation,
    *,
    orchestrator: Callable[[Path], Orchestrator],
    allowed_root: str | Path = DATA_DIR,
) -> PerturbationRun:
    """Run the baseline and the perturbed claim through the pipeline built by ``orchestrator(root)``.

    ``orchestrator`` receives the workspace root (its ``allowed_root``); e.g.
    ``lambda root: Orchestrator.full(allowed_root=root, contract_analyzer=analyzer)``.
    """
    if not isinstance(raw, dict):
        raise PerturbationError("a claim must be a JSON object")
    claim_id = raw.get("claim_id") if isinstance(raw.get("claim_id"), str) else None
    with tempfile.TemporaryDirectory(prefix="vericlaim-perturb-") as tmp:
        root = Path(tmp)
        pipeline = orchestrator(root)
        baseline_space = _workspace(raw, Path(base_dir), Path(allowed_root), root / "baseline")
        perturbed_space = _workspace(raw, Path(base_dir), Path(allowed_root), root / "perturbed")
        applied = _apply(perturbed_space, perturbation)
        label = claim_id or "claim"
        baseline = pipeline.process_claim(baseline_space.finish(), base_dir=baseline_space.root,
                                          source_ref=f"perturb:{label}:baseline")
        perturbed = pipeline.process_claim(perturbed_space.finish(), base_dir=perturbed_space.root,
                                           source_ref=f"perturb:{label}:perturbed")
    injected = None
    if perturbation.inject_citation is not None:
        perturbed, injected, note = inject_citation(perturbed, perturbation.inject_citation)
        applied.append(note)
    return PerturbationRun(claim_id=claim_id, applied=applied, baseline=baseline, perturbed=perturbed,
                           injected_citation=injected)
