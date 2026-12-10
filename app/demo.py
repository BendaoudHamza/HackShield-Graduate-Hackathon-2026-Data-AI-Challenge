"""Logic behind the Streamlit demo (no Streamlit imports, so it can be unit-tested).

- `catalog()`: the claims offered in the sidebar (sample claim, 4 synthetic, a few hidden v2).
- `degrade()`: a perturbed copy of a claim in a temporary folder; data/ is never written.
- `run_demo()`: runs the real pipeline and returns plain, display-ready data.
- `blind_arbiter_proof()`: re-runs arbiter + validator from a copy of evidence-store.json while
  every file open is blocked, and compares with the pipeline decision.
- `draw_detections()`: vision-model boxes drawn on a raster photo, plate stamp blurred (vericlaim.vision).
- `citation_support()`: do the decision's citations support its conclusion (vericlaim.traceability).
"""

import builtins
import contextlib
import io
import json
import random
import re
import shutil
import sys
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:  # `streamlit run app/streamlit_app.py` only adds app/
    sys.path.insert(0, str(REPO_ROOT))

from api import i18n  # noqa: E402
from vericlaim import vision  # noqa: E402
from vericlaim.agents.image import RASTER_EXT  # noqa: E402
from vericlaim.config import (  # noqa: E402
    RESULTS_DIR,
    SAMPLE_CLAIM,
    SYNTHETIC_CLAIMS,
    SYNTHETIC_EXPECTED,
)
from vericlaim.contract import load_contract  # noqa: E402
from vericlaim.evidence import EvidenceStoreError, store_to_dict, validate_store_dict  # noqa: E402
from vericlaim.facts import FRAUD_HIGH, FRAUD_MEDIUM, risk_label  # noqa: E402
from vericlaim.intake import load_claim  # noqa: E402
from vericlaim.models import EvidenceStore  # noqa: E402
from vericlaim.orchestrator import run_claim  # noqa: E402
from vericlaim.traceability import check_support  # noqa: E402
from vericlaim.validator import validate_decision  # noqa: E402

HIDDEN_V2_DIR = REPO_ROOT / "data" / "hidden-eval-v2"
PHOTO_DIR = REPO_ROOT / "data" / "demo-photo-claims"
AUDIO_DIR = REPO_ROOT / "data" / "demo-audio"  # PHO-001 again, with a synthetic voice statement
HIDDEN_PICKS = [  # one hidden v2 claim per interesting scenario, first match in the split
    "covered_new_estimate_layout",
    "contradiction_date+amount+severity",
    "contradiction_amount",
    "outside_policy_period",
    "missing_estimate",
    "mechanical_failure_excluded",
]
PHOTO_SUFFIXES = (".jpg", ".jpeg", ".png")
DEGRADATIONS = {
    "drop_attachment": "Drop an attachment",
    "shift_date": "Move the incident date out of the policy period",
    "corrupt_estimate": "Corrupt the repair estimate",
    "inflate_amount": "Inflate the declared amount x3",
}
# One plain sentence per degradation (audit page tiles).
DEGRADATION_HELP = {
    "drop_attachment": "Removes the repair quote from the copy (the photo when there is no quote).",
    "shift_date": "Moves the incident date 30 days outside the policy period.",
    "corrupt_estimate": "Overwrites the repair quote with random bytes.",
    "inflate_amount": "Multiplies the declared amount by three.",
}
# The perturbation of eval/perturb.py each degradation matches: its expectation is the tile's.
PERTURB_KIND = {
    "drop_attachment": "drop_attachment",
    "shift_date": "shift_date",
    "corrupt_estimate": "corrupt_estimate",
    "inflate_amount": "inflate_amount_x3",
}
FRAUD_THRESHOLDS = (FRAUD_MEDIUM, FRAUD_HIGH)  # the pipeline's own thresholds
AGENT_PREFIX = {
    "form": "ev-form-",
    "document": "ev-pdf-",
    "image": "ev-image-",
    "audio": "ev-audio-",
    "policy": "ev-policy-",
}


@dataclass(frozen=True)
class DemoClaim:
    """A claim offered in the demo."""

    key: str
    label: str
    group: str
    claims_path: Path
    claim_id: str | None
    expected: dict[str, Any] | None = None
    title: dict[str, str] = field(default_factory=dict)  # {"fr", "en"}: the declared incident


def claim_title(claims_path: Path, claim_id: str | None) -> dict[str, str]:
    """Incident title (api/i18n.py INCIDENT_TITLES); "(with photo)" when a real photo is attached."""
    record = raw_record(claims_path, claim_id) or {}
    incident = record.get("incident") or {}
    base = Path(claims_path).parent
    with_photo = any(
        p.lower().endswith(PHOTO_SUFFIXES) and (base / p).is_file() for p in _attachment_paths(record)
    )
    return i18n.claim_title(incident.get("type"), incident.get("description"), with_photo)


def make_claim(
    key: str, group: str, claims_path: Path, claim_id: str | None, expected: dict[str, Any] | None = None
) -> DemoClaim:
    """A catalog entry whose label and title come from the claim's own incident data."""
    title = claim_title(claims_path, claim_id)
    return DemoClaim(key, f"{key} · {title['en']}", group, claims_path, claim_id, expected, title)


def catalog() -> list[DemoClaim]:
    """Sample claim, the 4 synthetic claims, then a few hidden v2 claims (when the split exists)."""
    sample_expected = {
        "coverage_decision": "undetermined",
        "route": "human_review",
        "fraud_risk": "low",
        "required_citations": ["C-01"],
        "note": "policy period unknown in format A, so never auto-accepted (design decision)",
    }
    items = [make_claim("CLM-DEMO-001", "Dev", SAMPLE_CLAIM, None, sample_expected)]
    for e in json.loads(SYNTHETIC_EXPECTED.read_text(encoding="utf-8")):
        items.append(make_claim(e["claim_id"], "Dev", SYNTHETIC_CLAIMS, e["claim_id"], e))
    photo_expected = PHOTO_DIR / "expected.json"
    if photo_expected.is_file():
        for e in json.loads(photo_expected.read_text(encoding="utf-8")):
            items.append(make_claim(e["claim_id"], "Photos", PHOTO_DIR / "claims.json", e["claim_id"], e))
    audio_expected = AUDIO_DIR / "expected.json"
    if audio_expected.is_file():
        for e in json.loads(audio_expected.read_text(encoding="utf-8")):
            items.append(make_claim(e["claim_id"], "Voice", AUDIO_DIR / "claims.json", e["claim_id"], e))
    hidden_expected = HIDDEN_V2_DIR / "expected.json"
    if hidden_expected.is_file():
        labels = json.loads(hidden_expected.read_text(encoding="utf-8"))
        for scenario in HIDDEN_PICKS:
            e = next((x for x in labels if x["scenario"] == scenario), None)
            if e:
                items.append(
                    make_claim(e["claim_id"], "Hidden v2", HIDDEN_V2_DIR / "claims.json", e["claim_id"], e)
                )
    return items


def get_claim(key: str) -> DemoClaim:
    """The catalog entry for a claim key; KeyError if unknown."""
    return next(c for c in catalog() if c.key == key)


# ---------------------------------------------------------------- raw claim records


def raw_record(claims_path: Path, claim_id: str | None) -> dict[str, Any] | None:
    """The claim as written in its JSON file (format A object or one item of a format B array)."""
    try:
        data = json.loads(Path(claims_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(data, list):
        return next((c for c in data if isinstance(c, dict) and c.get("claim_id") == claim_id), None)
    return data if isinstance(data, dict) else None


def _attachment_paths(record: dict[str, Any]) -> list[str]:
    return [a["path"] if isinstance(a, dict) else a for a in record.get("attachments", [])]


def _set_attachment_paths(record: dict[str, Any], paths: list[str]) -> None:
    old = record.get("attachments", [])
    if old and isinstance(old[0], dict):
        by_name = {Path(a["path"]).name: a for a in old}
        record["attachments"] = [{**by_name[Path(p).name], "path": p} for p in paths]
    else:
        record["attachments"] = paths


def _policy_period(claims_path: Path, record: dict[str, Any]) -> tuple[date | None, date | None]:
    policy = record.get("policy") if isinstance(record.get("policy"), dict) else None
    if policy is None and record.get("policy_id"):
        try:
            policies = json.loads((Path(claims_path).parent / "policies.json").read_text(encoding="utf-8"))
            policy = next((p for p in policies if p.get("policy_id") == record["policy_id"]), None)
        except (OSError, ValueError):
            policy = None
    if not policy:
        return None, None
    start, end = policy.get("effective_from"), policy.get("effective_to")
    return (date.fromisoformat(start) if start else None, date.fromisoformat(end) if end else None)


def _shifted_date(old: date, start: date | None, end: date | None) -> date:
    """The "shift_date" degradation: 30 days after the policy end, or before its start when that would
    be in the future (a future date is invalid input, not a date outside the period)."""
    if end and end + timedelta(days=30) <= date.today():
        return end + timedelta(days=30)
    if start:
        return start - timedelta(days=30)
    return old - timedelta(days=200)


def degradation_expectations(claim: DemoClaim, baseline: dict[str, Any]) -> dict[str, Any]:
    """What each degradation must do to this claim, from eval/perturb.py's own expectations.

    The base is the claim's label when it has one, else the pipeline's undegraded decision
    (`baseline`, a submitted claim). A degradation that does not apply to the claim (nothing to
    drop or corrupt) maps to None.
    """
    from eval.perturb import _expectations

    label = claim.expected or {}
    labelled = all(k in label for k in ("coverage_decision", "route", "required_citations"))
    base = (
        label
        if labelled
        else {
            "coverage_decision": baseline["decision"],
            "route": baseline["route"],
            "required_citations": [c for c in baseline.get("citations", []) if re.fullmatch(r"C-\d{2}", c)],
        }
    )
    record = raw_record(claim.claims_path, claim.claim_id) or {}
    paths = _attachment_paths(record)
    estimate = any(p.lower().endswith((".txt", ".pdf")) for p in paths)
    image = any(p.lower().endswith((".svg", ".jpg", ".jpeg", ".png")) for p in paths)
    incident = record.get("incident") or {}
    amount = record.get("estimated_amount_eur", incident.get("estimated_amount_eur"))
    applies = {
        "drop_attachment": estimate or image,
        "shift_date": bool(incident.get("date")),
        "corrupt_estimate": estimate,
        "inflate_amount": isinstance(amount, int | float),
    }
    start, end = _policy_period(claim.claims_path, record)
    policy = {
        "effective_from": start.isoformat() if start else None,
        "effective_to": end.isoformat() if end else None,
    }
    out: dict[str, Any] = {"basis": "label" if labelled else "pipeline"}
    for key, kind in PERTURB_KIND.items():
        if not applies[key]:
            out[key] = None
            continue
        new = _shifted_date(date.fromisoformat(incident["date"]), start, end) if key == "shift_date" else None
        exp = _expectations(kind, base, policy, new)
        out[key] = {k: v for k, v in exp.__dict__.items() if v}
    return out


def degradation_check(
    expectations: dict[str, Any], options: tuple[str, ...], decision: dict[str, Any]
) -> dict[str, Any]:
    """For each active degradation: does the degraded run meet its expectation (eval.perturb.unmet)?"""
    from eval.perturb import Expectation, unmet

    out = {}
    for key in options:
        exp = expectations.get(key)
        if exp is not None:
            reasons = unmet(Expectation(**exp), decision)
            out[key] = {"met": not reasons, "reasons": reasons}
    return out


def degrade(
    claim: DemoClaim, options: list[str] | tuple[str, ...], work_dir: Path, seed: int = 2026
) -> tuple[Path, list[str]]:
    """Write a perturbed, self-contained copy of the claim under work_dir; return (claims file, notes)."""
    record = raw_record(claim.claims_path, claim.claim_id)
    if record is None:
        raise ValueError(f"claim {claim.key} not found")
    record = json.loads(json.dumps(record))
    src_dir = Path(claim.claims_path).parent
    att_dir = work_dir / "attachments"
    att_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for rel in _attachment_paths(record):
        src = (src_dir / rel).resolve()
        if src.is_file():
            shutil.copy2(src, att_dir / src.name)
        paths.append(f"attachments/{Path(rel).name}")
    _set_attachment_paths(record, paths)
    notes: list[str] = []
    rng = random.Random(seed)
    estimate = next((p for p in paths if p.lower().endswith((".txt", ".pdf"))), None)
    image = next((p for p in paths if p.lower().endswith((".svg", ".jpg", ".jpeg", ".png"))), None)
    incident = record.setdefault("incident", {})

    if "drop_attachment" in options:
        target = estimate or image
        if target:
            paths.remove(target)
            _set_attachment_paths(record, paths)
            notes.append(f"Dropped attachment {Path(target).name}.")
            estimate = None if target == estimate else estimate
        else:
            notes.append("No attachment to drop.")
    if "shift_date" in options:
        start, end = _policy_period(claim.claims_path, record)
        old = date.fromisoformat(incident["date"])
        new = _shifted_date(old, start, end)
        if end and new > end:
            notes.append(f"Incident date {old} -> {new} (policy period ends {end}).")
        elif start:
            notes.append(f"Incident date {old} -> {new} (policy period starts {start}).")
        else:
            notes.append(f"Incident date {old} -> {new} (policy period unknown in this claim).")
        incident["date"] = new.isoformat()
    if "corrupt_estimate" in options:
        if estimate:
            path = work_dir / estimate
            size = max(256, path.stat().st_size)
            path.write_bytes(bytes(rng.randrange(256) for _ in range(size)))
            notes.append(f"Overwrote {Path(estimate).name} with {size} random bytes.")
        else:
            notes.append("No repair estimate to corrupt.")
    if "inflate_amount" in options:
        holder = record if "estimated_amount_eur" in record else incident
        amount = holder.get("estimated_amount_eur")
        if isinstance(amount, int | float):
            holder["estimated_amount_eur"] = round(amount * 3, 2)
            notes.append(f"Declared amount {amount:g} -> {holder['estimated_amount_eur']:g} EUR.")
        else:
            notes.append("No declared amount to inflate.")

    if isinstance(json.loads(Path(claim.claims_path).read_text(encoding="utf-8")), list):
        claims_file = work_dir / "claims.json"
        claims_file.write_text(json.dumps([record], indent=2), encoding="utf-8")
        policies = src_dir / "policies.json"
        if policies.is_file():
            shutil.copy2(policies, work_dir / "policies.json")
    else:
        claims_file = work_dir / "claim.json"
        claims_file.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return claims_file, notes


# ---------------------------------------------------------------- pipeline run


def _read_attachments(claims_path: Path, claim_id: str | None) -> list[dict[str, Any]]:
    res = load_claim(claims_path, claim_id=claim_id)
    if res.claim is None:
        return []
    out = []
    for a in res.claim.attachments:
        item: dict[str, Any] = {
            "name": a.path.name,
            "kind": a.kind,
            "suffix": a.path.suffix.lower(),
            "exists": a.exists,
            "readable": a.readable,
            "issue": a.issue,
            "text": None,
            "data": None,
        }
        if a.exists:
            raw = a.path.read_bytes()
            item["size"] = len(raw)
            if item["suffix"] == ".svg" or item["suffix"] in {".txt", ".md"}:
                text = raw.decode("utf-8", errors="replace")
                item["text"] = text
                item["binary"] = text.count("�") > max(3, len(text) // 50)
            elif item["suffix"] in RASTER_EXT:
                item["data"] = raw
        out.append(item)
    return out


def clause_texts() -> dict[str, dict[str, str]]:
    """Contract clauses as {id: {title, text}} for display."""
    return {cid: {"title": c.title, "text": c.text} for cid, c in load_contract().as_dict().items()}


def run_demo(key: str, options: tuple[str, ...] = (), llm: bool = False) -> dict[str, Any]:
    """Run the pipeline on a catalog claim (optionally degraded) inside a temporary folder.

    `llm` also runs the optional natural-language writer (local Ollama); the decision is unchanged.
    """
    return run_demo_claim(get_claim(key), options, llm)


def run_demo_claim(claim: DemoClaim, options: tuple[str, ...] = (), llm: bool = False) -> dict[str, Any]:
    """`run_demo` for any DemoClaim (catalog or submitted in the web app); outputs go to a temp folder."""
    key = claim.key
    tmp = Path(tempfile.mkdtemp(prefix="vericlaim-demo-"))
    try:
        path, notes = (claim.claims_path, [])
        if options:
            path, notes = degrade(claim, options, tmp / "input")
        record = raw_record(path, claim.claim_id)
        attachments = _read_attachments(path, claim.claim_id)
        res = run_claim(path, claim_id=claim.claim_id, out_root=tmp / "out", llm=llm)
        store = store_to_dict(res.store)
        try:
            validate_store_dict(store)
            schema_valid, schema_error = True, None
        except EvidenceStoreError as exc:
            schema_valid, schema_error = False, str(exc)
        letter = res.files["letter"].read_text(encoding="utf-8") if res.files.get("letter") else None
        return {
            "key": key,
            "options": list(options),
            "degradations": notes,
            "label": claim.label,
            "group": claim.group,
            "expected": None if options else claim.expected,
            "record": record,
            "attachments": attachments,
            "decision": res.decision.model_dump(mode="json"),
            "store": store,
            "trace": res.trace,
            "letter": letter,
            "writer": res.trace.get("writer", {}),
            "explanation_natural": res.writer.explanation if res.writer else None,
            "letter_natural": res.writer.letter if res.writer else None,
            "schema_valid": schema_valid,
            "schema_error": schema_error,
            "clauses": clause_texts(),
        }
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def agent_evidences(store: dict[str, Any], agent: str) -> list[dict[str, Any]]:
    """Evidences produced by one agent, selected by its evidence-id prefix."""
    prefix = AGENT_PREFIX.get(agent, "\0")
    return [e for e in store.get("evidences", []) if e["evidence_id"].startswith(prefix)]


def agent_method(agent: str, evidences: list[dict[str, Any]]) -> str:
    """Human-readable method of a specialist (SVG fallback vs vision model for images)."""
    if agent == "image":
        methods = {str(e.get("attributes", {}).get("method")) for e in evidences}
        if any(m.startswith("yolo") for m in methods):
            return "Vision model (YOLO11s)"
        if "svg_text_metadata" in methods:
            return "SVG text fallback (reads embedded text, not vision)"
        return "No image analysed"
    if agent == "audio":
        methods = sorted({str(e.get("attributes", {}).get("method") or "") for e in evidences} - {""})
        if not methods:
            return "No voice statement"
        models = ", ".join(m.replace("faster_whisper_", "faster-whisper ").replace("_", " ") for m in methods)
        return f"Speech-to-text ({models}) and value extraction"
    return {
        "form": "Form field parsing",
        "document": "Rule-based text extraction (labels, amounts, dates)",
        "policy": "Policy lookup (period, coverage, deductible)",
    }.get(agent, "-")


def risk_band(score: float) -> str:
    """Fraud-risk band of a score, using the pipeline's thresholds."""
    return risk_label(score, evidence_missing=False)


# ---------------------------------------------------------------- blind arbiter


@contextlib.contextmanager
def no_file_access() -> Iterator[list[str]]:
    """Block builtins.open / io.open for the duration of the block and record every attempt."""
    attempts: list[str] = []
    real_open = builtins.open

    def guarded(file: Any, *args: Any, **kwargs: Any) -> Any:
        attempts.append(str(file))
        raise PermissionError(f"blind arbiter: file access blocked ({file})")

    builtins.open = guarded  # type: ignore[assignment]
    io.open = guarded  # type: ignore[assignment]
    try:
        yield attempts
    finally:
        builtins.open = real_open
        io.open = real_open


def blind_arbiter_proof(store: dict[str, Any], decision: dict[str, Any]) -> dict[str, Any]:
    """Re-decide from a copy of evidence-store.json alone, with file access blocked, and compare."""
    clauses = load_contract().as_dict()  # the contract is an arbiter input in the pipeline too
    with tempfile.TemporaryDirectory(prefix="vericlaim-blind-") as tmp:
        copy = Path(tmp) / "evidence-store.json"
        copy.write_text(json.dumps(store), encoding="utf-8")
        contents = sorted(p.name for p in Path(tmp).iterdir())
        loaded = EvidenceStore.model_validate_json(copy.read_text(encoding="utf-8"))
        error = None
        with no_file_access() as attempts:
            try:
                blind = validate_decision(loaded, clauses).decision.model_dump(mode="json")
            except Exception as exc:  # reported, never hidden
                blind, error = None, f"{type(exc).__name__}: {exc}"
    diff = (
        {
            k: {"pipeline": decision.get(k), "blind": blind.get(k)}
            for k in decision
            if decision.get(k) != blind.get(k)
        }
        if blind
        else {}
    )
    return {
        "identical": blind is not None and not diff,
        "diff": diff,
        "file_access_attempts": attempts,
        "folder_contents": contents,
        "decision": blind,
        "error": error,
    }


# ---------------------------------------------------------------- vision hook


def draw_detections(image: bytes, detections: list[dict[str, Any]]) -> bytes:
    """Annotated JPEG of a raster photo for display: plate stamp blurred, downscaled, boxes drawn.

    This is the only path by which the app shows a photo. The top-left VehiDE stamp (licence
    plate, timestamp) is always blurred (`vision.blur_stamp`); the detector ran on the original.
    Detections come from the YOLO image evidence, `attributes["detections"]`: each is
    {"box": [x1, y1, x2, y2] in pixels, "class": str, "confidence": float} (the older
    {"bbox", "label"} keys are accepted too). With no detections the photo is only blurred and downscaled.
    """
    return vision.draw_detections(image, detections, blur=True)


def citation_support(store: dict[str, Any], decision: dict[str, Any]) -> dict[str, Any]:
    """Whether the decision's citations support its conclusion (metric only)."""
    check = check_support(decision, EvidenceStore.model_validate(store))
    return {
        "supported": check.supported,
        "rule": check.rule,
        "unsupported_citations": check.unsupported_citations,
        "missing_required": check.missing_required,
    }


def letter_markdown(letter: str | None) -> str:
    """The draft letter with its top-level title shown as bold text instead of a page heading."""
    if not letter:
        return "_No letter written._"
    lines = letter.splitlines()
    if lines and lines[0].startswith("#"):
        lines[0] = f"**{lines[0].lstrip('#').strip()}**"
    return "\n".join(lines)


# ---------------------------------------------------------------- evaluation tab

IMAGE_LINE = re.compile(r"^!\[(?P<alt>[^\]]*)\]\((?P<src>[^)]+)\)\s*$")


def split_markdown_images(markdown: str, base: Path = RESULTS_DIR) -> list[tuple[str, str, Path | None]]:
    """Split a Markdown report into ("md", text, None) and ("img", alt, path) blocks."""
    blocks: list[tuple[str, str, Path | None]] = []
    buf: list[str] = []
    for line in markdown.splitlines():
        m = IMAGE_LINE.match(line)
        if m:
            if buf:
                blocks.append(("md", "\n".join(buf), None))
                buf = []
            blocks.append(("img", m["alt"], base / m["src"]))
        else:
            buf.append(line)
    if buf:
        blocks.append(("md", "\n".join(buf), None))
    return blocks
