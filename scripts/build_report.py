#!/usr/bin/env python3
"""Build the offline VeriClaim evaluation report and two defense slides.

Task 13 metrics.json contract
----------------------------
All fields in METRICS_SCHEMA are required except charts. Use JSON numbers for
rates (fractions in [0, 1]), counts (non-negative integers) and latency (ms).
Use null for an undefined rate, including OCR accuracy without OCR cases and
A/B agreement in the no-image ablation. Missing values are validation errors.
An empty list or object means the evaluator recorded no entries. Extra metrics
may be added without affecting this renderer.

  metadata: generated_at (ISO timestamp), git_commit, heldout_manifest_sha256
    (SHA-256 of MANIFEST.sha256), heldout_commit, pipeline_version, api_cost_eur,
    offline_verified (boolean).
  splits.dev and splits.heldout: case_count, decision_accuracy, route_accuracy,
    human_review_rate, fraud_review_rate, invalid_citation_rate,
    extraction_accuracy, ocr_accuracy, retrieval_recall_at_k {k, recall},
    fraud_review_metrics {precision, recall, f1, tp, fp, tn, fn},
    confusion_matrix {labels, matrix} (expected rows, predicted columns, same
    label order), latency_ms {p50, p95, mean}, stage_failures {stage: value}
    (JSON integers are counts, decimal numbers are rates, including 0.0/1.0).
  threshold_sweep: held-out score-cutoff rows with threshold, precision,
    recall, f1, fp, fn, flagged. Use unique thresholds in [0.30, 0.70] and
    include 0.30, 0.60 and 0.70. Additional tested cutoffs are rendered in order.
  image_ablation.with_image and image_ablation.without_image: decision_accuracy,
    route_accuracy, fraud_review_f1, ablation_sensitive_caught,
    ablation_sensitive_total, ab_agreement_rate. Use the held-out split for both.
  error_analysis: held-out false_positives and false_negatives lists of
    {claim_id, expected, predicted, reason}, plus unmeasured_errors (strings).
    Positives are fraud referrals. The slides show the first case of each kind
    and up to three unmeasured items. Put the intended defense examples first.
  citation_mismatches: optional held-out list of
    {claim_id, expected_citations, predicted_citations, note}. The report also
    displays splits.heldout.citation_exact_accuracy when supplied.
  charts: optional map of chart name to a PNG path relative to charts_dir (or
    to metrics.json for the CLI default). Conventional PNG filenames may also
    be used without an entry in charts. Charts are embedded as local snapshots.

Run with the repository virtual environment:
    python scripts/build_report.py --metrics results/metrics.json --output-dir report
"""

from __future__ import annotations

import argparse
from base64 import b64encode
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from html import escape
from io import BytesIO
import json
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import shorten

from jsonschema import Draft202012Validator
from jsonschema.validators import extend
import pymupdf


def _object(**fields: dict) -> dict:
    return {"type": "object", "properties": fields, "required": list(fields)}


def _array(items: dict) -> dict:
    return {"type": "array", "items": items}


_TEXT = {"type": "string", "minLength": 1}
_COUNT = {"type": "integer", "minimum": 0}
_NUMBER = {"type": "number", "minimum": 0}
_FRACTION = {"type": "number", "minimum": 0, "maximum": 1}
_RATE = {**_FRACTION, "type": ["number", "null"]}
_PRF = {"precision": _RATE, "recall": _RATE, "f1": _RATE}
_ERROR_CASE = _object(claim_id=_TEXT, expected=_TEXT, predicted=_TEXT, reason=_TEXT)
_SPLIT = _object(
    case_count=_COUNT,
    decision_accuracy=_RATE,
    route_accuracy=_RATE,
    human_review_rate=_RATE,
    fraud_review_rate=_RATE,
    invalid_citation_rate=_RATE,
    extraction_accuracy=_RATE,
    ocr_accuracy=_RATE,
    retrieval_recall_at_k=_object(k={"type": "integer", "minimum": 1}, recall=_RATE),
    fraud_review_metrics=_object(**_PRF, tp=_COUNT, fp=_COUNT, tn=_COUNT, fn=_COUNT),
    confusion_matrix=_object(
        labels={**_array(_TEXT), "minItems": 1, "uniqueItems": True},
        matrix=_array(_array(_COUNT)),
    ),
    latency_ms=_object(p50=_NUMBER, p95=_NUMBER, mean=_NUMBER),
    stage_failures={
        "type": "object",
        "additionalProperties": {"anyOf": [_COUNT, _FRACTION]},
    },
)
_ABLATION = _object(
    decision_accuracy=_RATE,
    route_accuracy=_RATE,
    fraud_review_f1=_RATE,
    ablation_sensitive_caught=_COUNT,
    ablation_sensitive_total=_COUNT,
    ab_agreement_rate=_RATE,
)
METRICS_SCHEMA = _object(
    metadata=_object(
        generated_at=_TEXT,
        git_commit=_TEXT,
        heldout_manifest_sha256={**_TEXT, "pattern": "^[a-fA-F0-9]{64}$"},
        heldout_commit=_TEXT,
        pipeline_version=_TEXT,
        api_cost_eur=_NUMBER,
        offline_verified={"type": "boolean"},
    ),
    splits=_object(dev=_SPLIT, heldout=_SPLIT),
    threshold_sweep=_array(_object(
        threshold={"type": "number", "minimum": 0.30, "maximum": 0.70},
        **_PRF, fp=_COUNT, fn=_COUNT, flagged=_COUNT,
    )),
    image_ablation=_object(with_image=_ABLATION, without_image=_ABLATION),
    error_analysis=_object(
        false_positives=_array(_ERROR_CASE),
        false_negatives=_array(_ERROR_CASE),
        unmeasured_errors=_array(_TEXT),
    ),
)
METRICS_SCHEMA["properties"]["charts"] = {"type": "object", "additionalProperties": _TEXT}

# Python's JSON decoder also accepts NaN and Infinity. Neither is a measurement.
_JSON_TYPES = Draft202012Validator.TYPE_CHECKER.redefine_many({
    "number": lambda _, value: type(value) is int or (type(value) is float and isfinite(value)),
    "integer": lambda _, value: type(value) is int,
})
_VALIDATOR = extend(Draft202012Validator, type_checker=_JSON_TYPES)(METRICS_SCHEMA)
_OPERATING_THRESHOLD = 0.60


def validate_metrics(data: dict) -> dict:
    """Return the validated input unchanged, or raise with the invalid field paths."""
    errors = []
    for error in _VALIDATOR.iter_errors(data):
        path = ".".join(map(str, error.absolute_path))
        if error.validator == "required":
            errors.extend(
                f"{path + '.' if path else ''}{field} is required"
                for field in error.validator_value if field not in error.instance
            )
        else:
            errors.append(f"{path or 'metrics'} {error.message}")
    if errors:
        raise ValueError("Invalid metrics.json: " + "; ".join(dict.fromkeys(errors)))

    for split in ("dev", "heldout"):
        confusion = data["splits"][split]["confusion_matrix"]
        size = len(confusion["labels"])
        if len(confusion["matrix"]) != size or any(len(row) != size for row in confusion["matrix"]):
            errors.append(f"splits.{split}.confusion_matrix.matrix must be square and match labels")

    thresholds = [row["threshold"] for row in data["threshold_sweep"]]
    for threshold in (0.30, _OPERATING_THRESHOLD, 0.70):
        if threshold not in thresholds:
            errors.append(f"threshold_sweep is missing threshold {threshold:.2f}")
    if len(set(thresholds)) != len(thresholds):
        errors.append("threshold_sweep.threshold values must be unique")

    for variant in ("with_image", "without_image"):
        ablation = data["image_ablation"][variant]
        if ablation["ablation_sensitive_caught"] > ablation["ablation_sensitive_total"]:
            errors.append(f"image_ablation.{variant}.ablation_sensitive_caught exceeds the total")
    if errors:
        raise ValueError("Invalid metrics.json: " + "; ".join(errors))
    return data


_BASE_CSS = """
body { font-family: sans-serif; color: #1a2b3c; line-height: 1.35; margin: 0; }
h1, h2, h3 { color: #102c41; line-height: 1.12; page-break-after: avoid; }
h1 { margin: 0 0 12pt; }
h2 { margin: 16pt 0 6pt; }
h3 { margin: 9pt 0 4pt; }
p { margin: 0 0 7pt; }
table { width: 100%; border-collapse: collapse; margin: 4pt 0 10pt; }
th, td { text-align: left; vertical-align: top; padding: 4pt 6pt;
         border-bottom: 0.6pt solid #d3dfe5; }
thead th { background-color: #e3eef2; color: #102c41; }
tbody th { font-weight: normal; }
.kicker { color: #126865; font-size: 10pt; font-weight: bold; }
.callout { background-color: #e6f2ef; border-left: 3pt solid #127872; padding: 9pt 12pt; }
.note { color: #475c69; }
figure { margin: 7pt 0 12pt; page-break-inside: avoid; }
figcaption { color: #475c69; font-size: 9pt; }
ul { margin: 3pt 0 8pt; padding-left: 16pt; }
li { margin-bottom: 3pt; }
"""
_REPORT_CSS = _BASE_CSS + """
body { font-size: 10.5pt; }
h1 { font-size: 34pt; }
h2 { font-size: 19pt; }
h3 { font-size: 12pt; }
code { font-family: monospace; font-size: 9pt; }
.citation-completeness th[scope="row"] { white-space: nowrap; }
.report-section + .report-section { page-break-before: always; }
@media screen { body { max-width: 68ch; margin: 2rem auto; padding: 0 1rem; } }
"""
_SLIDE_CSS = _BASE_CSS + """
body { font-size: 14pt; }
h1 { font-size: 30pt; }
h2 { font-size: 19pt; margin-top: 10pt; }
p { margin-bottom: 6pt; }
.kpis { margin: 8pt 0 11pt; }
.kpis td { background-color: #e6f2ef; width: 33%; padding: 9pt 12pt; border: 2pt solid #fff; }
.kpis strong { font-size: 22pt; color: #0b645f; }
.slide figure { text-align: center; }
.citation-note { font-size: 12pt; }
.slide + .slide { page-break-before: always; }
@media screen {
  body { max-width: 960pt; margin: 2rem auto; padding: 0 1rem; }
  .slide { border-bottom: 1px solid #d3dfe5; padding: 1rem 0; }
}
"""

_REPORT_TITLE = "VeriClaim Evaluation Report"
_SLIDES_TITLE = "VeriClaim Defense Slides"
_SPLITS = ("dev", "heldout")
_SPLIT_LABELS = ("Development", "Frozen held-out")
_CHART_LABELS = {
    "confusion_matrix": "Confusion matrix",
    "threshold_sweep": "Fraud threshold sweep",
    "image_ablation": "Image ablation",
    "latency_breakdown": "Latency breakdown",
}
_REPORT_NAME = "VeriClaim_Report"
_SLIDES_NAME = "VeriClaim_Slides"
_UNDEFINED = "Not measured"


def _number(value: int | float | Decimal, *, decimals: int | None = None) -> str:
    number = Decimal(str(value))
    if decimals is not None:
        number = round(number, decimals)
    if number == 0:
        return "0"
    return format(number.normalize(), "f")


def _percent(value: int | float | None) -> str:
    return _UNDEFINED if value is None else f"{_number(Decimal(str(value)) * 100, decimals=2)}%"


def _delta(with_image: float | None, without_image: float | None) -> str:
    if with_image is None or without_image is None:
        return _UNDEFINED
    change = round((Decimal(str(with_image)) - Decimal(str(without_image))) * 100, 2)
    return f"{'+' if change > 0 else ''}{_number(change)} pp"


def _euros(value: int | float) -> str:
    amount = Decimal(str(value))
    return f"€{amount:.2f}" if amount == round(amount, 2) else f"€{_number(amount)}"


def _threshold(value: float) -> str:
    return f"{value:.2f}" if round(value, 2) == value else _number(value)


def _table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    columns = "".join(f'<th scope="col">{escape(label)}</th>' for label in headers)
    body = []
    for first, *rest in rows:
        cells = "".join(f"<td>{escape(str(value))}</td>" for value in rest)
        body.append(f'<tr><th scope="row">{escape(str(first))}</th>{cells}</tr>')
    return f"<table><thead><tr>{columns}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def _html(title: str, css: str, content: str) -> str:
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{title}</title>'
        f"<style>{css}</style></head><body>{content}</body></html>\n"
    )


@dataclass(frozen=True)
class _Chart:
    label: str
    data: bytes
    width: int
    height: int

    def figure(self, max_width: int = 480, max_height: int = 240, *, caption: bool = True) -> str:
        scale = min(max_width / self.width, max_height / self.height, 1)
        w, h = max(1, round(self.width * scale)), max(1, round(self.height * scale))
        source = b64encode(self.data).decode("ascii")
        label = escape(self.label)
        figcaption = f"<figcaption>{label}</figcaption>" if caption else ""
        return (
            f'<figure><img src="data:image/png;base64,{source}" width="{w}" height="{h}" '
            f'alt="{label}">{figcaption}</figure>'
        )


def _load_charts(metrics: dict, charts_dir: Path | None) -> dict[str, _Chart]:
    if charts_dir is None:
        return {}
    root = charts_dir.resolve()
    charts = {}
    paths = {name: f"{name}.png" for name in _CHART_LABELS}
    paths.update(metrics.get("charts", {}))
    for name, filename in paths.items():
        relative = Path(filename)
        if relative.is_absolute() or relative.suffix.lower() != ".png":
            continue
        try:
            path = (root / relative).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                continue
            data = path.read_bytes()
            if not data.startswith(b"\x89PNG\r\n\x1a\n"):
                continue
            pixmap = pymupdf.Pixmap(data)
        except (OSError, RuntimeError, ValueError, pymupdf.mupdf.FzErrorBase):
            continue
        label = _CHART_LABELS.get(name, name.replace("_", " ").capitalize())
        charts[name] = _Chart(label, data, pixmap.width, pixmap.height)
    return charts


_SPLIT_ROWS = (
    ("Cases", "case_count", str),
    ("Decision accuracy", "decision_accuracy", _percent),
    ("Route accuracy", "route_accuracy", _percent),
    ("Human-review rate", "human_review_rate", _percent),
    ("Fraud-review rate", "fraud_review_rate", _percent),
    ("Invalid citations", "invalid_citation_rate", _percent),
    ("Extraction accuracy", "extraction_accuracy", _percent),
    ("OCR accuracy", "ocr_accuracy", _percent),
)


def _split_table(metrics: dict) -> str:
    splits = [metrics["splits"][name] for name in _SPLITS]
    rows = [[label, *(formatter(split[key]) for split in splits)] for label, key, formatter in _SPLIT_ROWS]
    rows.append([
        "Retrieval recall",
        *(f"{_percent(r['recall'])} at k={r['k']}" for r in
          (split["retrieval_recall_at_k"] for split in splits)),
    ])
    for key in ("precision", "recall", "f1", "tp", "fp", "tn", "fn"):
        label = key.upper() if len(key) == 2 else key
        formatter = _percent if key in _PRF else str
        rows.append([f"Fraud review · {label}", *(formatter(s["fraud_review_metrics"][key]) for s in splits)])
    return _table(("Metric", *_SPLIT_LABELS), rows)


def _ablation_table(metrics: dict) -> str:
    with_image = metrics["image_ablation"]["with_image"]
    without_image = metrics["image_ablation"]["without_image"]
    rows = []
    for label, key in (("Decision accuracy", "decision_accuracy"), ("Route accuracy", "route_accuracy"),
                       ("Fraud-review F1", "fraud_review_f1"), ("SVG A/B agreement", "ab_agreement_rate")):
        a, b = with_image[key], without_image[key]
        rows.append((label, _percent(a), _percent(b), _delta(a, b)))
    caught, total = "ablation_sensitive_caught", "ablation_sensitive_total"
    rows.append((
        "Ablation-sensitive cases caught",
        f"{with_image[caught]} / {with_image[total]}",
        f"{without_image[caught]} / {without_image[total]}",
        f"{with_image[caught] - without_image[caught]:+d} cases",
    ))
    return _table(("Held-out metric", "With image", "Without image", "Change"), rows)


def _list(items: Iterable[str], *, empty: str) -> str:
    rows = "".join(f"<li>{escape(item)}</li>" for item in items)
    return f"<ul>{rows}</ul>" if rows else f'<p class="note">{empty}</p>'


def _errors(title: str, cases: list[dict]) -> str:
    heading = f"<h3>{title} ({len(cases)})</h3>"
    if not cases:
        return heading + '<p class="note">No cases recorded.</p>'
    return heading + _list(
        (f"{case['claim_id']} · expected {case['expected']}, predicted {case['predicted']}. "
         f"{case['reason']}" for case in cases),
        empty="No cases recorded.",
    )


def _citation_completeness(metrics: dict) -> str:
    mismatches = metrics.get("citation_mismatches")
    if not mismatches:
        return ""

    heldout = metrics["splits"]["heldout"]
    accuracy = heldout.get("citation_exact_accuracy")
    summary = ""
    if accuracy is not None:
        total = heldout["case_count"]
        summary = (
            f"<p>Held-out citation exact accuracy · "
            f"{total - len(mismatches)}/{total} = {_percent(accuracy)}</p>"
        )
    rows = (
        (case["claim_id"], ", ".join(case["expected_citations"]) or "None",
         ", ".join(case["predicted_citations"]) or "None", case["note"])
        for case in mismatches
    )
    return (
        '<div class="citation-completeness"><h3>Untuned Citation Completeness</h3>' + summary
        + _table(("Claim ID", "Expected citations", "Predicted citations", "Note"), rows)
        + "</div>"
    )


def _latency_table(metrics: dict) -> str:
    latency = [metrics["splits"][split]["latency_ms"] for split in _SPLITS]
    return _table(("Latency (ms)", *_SPLIT_LABELS), (
        (key, *(_number(values[key], decimals=2) for values in latency)) for key in ("p50", "p95", "mean")
    ))


def _stage_table(metrics: dict) -> str:
    dev, heldout = (metrics["splits"][split]["stage_failures"] for split in _SPLITS)
    stages = sorted(dev.keys() | heldout.keys())

    def display(stage: str, values: dict) -> str:
        value = values.get(stage)
        if value is None:
            return _UNDEFINED
        return f"{value} cases" if isinstance(value, int) else _percent(value)

    if not stages:
        return '<p class="note">No stage failures recorded.</p>'
    return _table(("Stage failures", *_SPLIT_LABELS), (
        (stage, display(stage, dev), display(stage, heldout)) for stage in stages
    ))


def _threshold_summary(rows: list[dict]) -> str:
    current = next(row for row in rows if row["threshold"] == _OPERATING_THRESHOLD)
    low, high = rows[0], rows[-1]
    return (
        f'<p class="callout">The configured high band starts at {_OPERATING_THRESHOLD:.2f}. '
        f"At that cutoff the sweep flagged {current['flagged']} cases, with {current['fp']} "
        f"false positives and {current['fn']} false negatives. At {_threshold(low['threshold'])}, "
        f"the counts were {low['fp']} FP and {low['fn']} FN. At {_threshold(high['threshold'])}, "
        f"they were {high['fp']} FP and {high['fn']} FN. "
        "The cutoff keeps the two timing clues below the high band while a backdated estimate "
        "combined with a material amount discrepancy reaches it. "
        "The routing rules can also refer a material contradiction below the score cutoff.</p>"
    )


def _report_contents(metrics: dict, charts: dict[str, _Chart]) -> tuple[str, ...]:
    meta = metrics["metadata"]
    dev, heldout = (metrics["splits"][name] for name in _SPLITS)
    errors = metrics["error_analysis"]
    sweep = sorted(metrics["threshold_sweep"], key=lambda row: row["threshold"])
    offline = "Verified" if meta["offline_verified"] else "Unverified"

    def chart(name: str) -> str:
        return charts[name].figure() if name in charts else ""

    introduction = f"""
      <p class="kicker">Synthetic auto-claim evaluation</p>
      <h1>{_REPORT_TITLE}</h1>
      <h2>Executive Summary</h2>
      <p>VeriClaim extracts claim facts, checks evidence across modalities and uses cited
      policy rules to triage auto claims.</p>
      <p class="callout">Across {heldout['case_count']} frozen held-out cases, decision accuracy
      was <strong>{_percent(heldout['decision_accuracy'])}</strong>, route accuracy was
      <strong>{_percent(heldout['route_accuracy'])}</strong>, and the invalid citation rate was
      <strong>{_percent(heldout['invalid_citation_rate'])}</strong>. Fraud-review labels measure
      referrals for investigation.</p>

      <h2>Architecture &amp; Blind Boundary</h2>
      <p>Intake validates references. Specialists transcribe form and policy fields, extract
      labeled document facts using PyMuPDF and Tesseract where applicable, and check synthetic
      SVG damage markers. The EvidenceStore carries source references, confidence and explicit
      absence records through schema and model validation.</p>
      <p>Consistency, fraud scoring and coverage consume the EvidenceStore. The blind
      adjudication interface receives the validated store. Supporting facts are traceable
      by evidence ID, and applicable clause evidence carries the exact policy text.
      Contract retrieval measures how often the rule-selected clause appears in the top k.</p>

      <h2>Datasets &amp; Frozen Held-Out Provenance</h2>
      <p>The development split has {dev['case_count']} evaluated cases. The held-out split is
      independently authored and labeled before evaluation, with disjoint claim IDs, policy
      IDs and attachments. Repository fixtures use synthetic claims and assets with zero PII.</p>
      <p>Evaluation run <strong>{escape(meta['generated_at'])}</strong> ·
      Pipeline <strong>{escape(meta['pipeline_version'])}</strong><br>
      Evaluation commit <code>{escape(meta['git_commit'])}</code><br>
      Frozen held-out commit <code>{escape(meta['heldout_commit'])}</code><br>
      Held-out manifest SHA-256<br><code>{escape(meta['heldout_manifest_sha256'])}</code></p>

    """
    evaluation = f"""
      <h2>Evaluation Results</h2>
      { _split_table(metrics) }
      <p class="note">Rates use the evaluator's eligible cases. Undefined rates are marked
      “Not measured.”</p>
      { _citation_completeness(metrics) }
    """
    confusion_matrices = """
      <h2>Confusion Matrices</h2>
      <p class="note">Confusion matrices count expected labels down rows and predicted labels
      across columns.</p>
    """
    for label, split in zip(_SPLIT_LABELS, (dev, heldout), strict=True):
        confusion = split["confusion_matrix"]
        labels = confusion["labels"]
        matrix_rows = ([name, *row] for name, row in zip(labels, confusion["matrix"], strict=True))
        table = _table(("Expected / predicted", *labels), matrix_rows)
        confusion_matrices += f"<h3>{label} confusion matrix</h3>{table}"

    confusion_matrices += chart("confusion_matrix")
    multimodal = f"""
      <h2>Multimodal Ablation &amp; Conflict Summary</h2>
      { _ablation_table(metrics) }
      <p>Chronology, amounts and image zones produce citable conflicts. An intact view that
      covers the reported zone can contradict the claim. A view that omits the zone leaves a
      visibility gap for human review. A/B agreement is calculated among SVGs with two damage
      determinations.</p>
      { chart('image_ablation') }
    """
    threshold_analysis = f"""
      <h2>Fraud Threshold Sweep &amp; FP/FN Analysis</h2>
      { _threshold_summary(sweep) }
    """
    threshold_analysis += _table(("Cutoff", "Precision", "Recall", "F1", "FP", "FN", "Flagged"), (
        (_threshold(row["threshold"]), *(_percent(row[key]) for key in _PRF),
         row["fp"], row["fn"], row["flagged"]) for row in sweep
    ))
    threshold_analysis += f"""
      { chart('threshold_sweep') }
      { _errors('False positives', errors['false_positives']) }
      { _errors('False negatives', errors['false_negatives']) }

    """
    operations = f"""
      <h2>Operational Profile</h2>
      <p class="callout">API spend <strong>{_euros(meta['api_cost_eur'])}</strong> · Offline
      execution <strong>{offline}</strong>. API spend excludes local compute.</p>
      { _latency_table(metrics) }
      { _stage_table(metrics) }
      { chart('latency_breakdown') }

      <h2>Honest Limits &amp; Unmeasured Risks</h2>
      <p>SVG checks recognize synthetic damage markers in designed views. Real-world photos
      introduce lighting, occlusion, pose and damage patterns beyond that scope.
      OCR reliability depends on scan quality, language support and document layout.
      Synthetic referral labels establish no estimate of real-world fraud prevalence or loss.</p>
      { _list(errors['unmeasured_errors'], empty='No additional unmeasured errors recorded.') }
    """
    operations += "".join(asset.figure() for name, asset in charts.items() if name not in _CHART_LABELS)
    omitted = (set(_CHART_LABELS) | set(metrics.get("charts", {}))) - charts.keys()
    if omitted:
        names = ", ".join(_CHART_LABELS.get(name, name.replace("_", " ")) for name in sorted(omitted))
        operations += f'<p class="note">Optional charts unavailable · {escape(names)}.</p>'
    return introduction, evaluation, confusion_matrices, multimodal, threshold_analysis, operations


def _report_html(contents: tuple[str, ...]) -> str:
    return _html(_REPORT_TITLE, _REPORT_CSS, "".join(
        f'<div class="report-section">{body}</div>' for body in contents
    ))


def render_report_html(metrics: dict, *, charts_dir: Path | None = None) -> str:
    """Render complete, self-contained HTML for the A4 report."""
    return _report_html(_report_contents(validate_metrics(metrics), _load_charts(metrics, charts_dir)))


def _kpis(*items: tuple[str, str]) -> str:
    cells = "".join(
        f"<td><strong>{escape(value)}</strong><br>{escape(label)}</td>" for label, value in items
    )
    return f'<table class="kpis" role="presentation"><tbody><tr>{cells}</tr></tbody></table>'


def _slide_error(title: str, cases: list[dict]) -> str:
    if not cases:
        return f"<p><strong>{title}</strong> · No cases recorded.</p>"
    case = cases[0]
    claim_id = escape(case["claim_id"])
    reason = escape(shorten(case["reason"], width=140, placeholder="…"))
    return f"<p><strong>{title}</strong> · {claim_id} · {reason}</p>"


def _slide_contents(metrics: dict, charts: dict[str, _Chart]) -> tuple[str, str]:
    dev, heldout = (metrics["splits"][name] for name in _SPLITS)
    meta = metrics["metadata"]
    fraud = heldout["fraud_review_metrics"]
    with_image = metrics["image_ablation"]["with_image"]
    without_image = metrics["image_ablation"]["without_image"]
    errors = metrics["error_analysis"]
    route_delta = _delta(with_image["route_accuracy"], without_image["route_accuracy"])
    decision_delta = _delta(with_image["decision_accuracy"], without_image["decision_accuracy"])
    offline = "Offline verified" if meta["offline_verified"] else "Offline unverified"
    unmeasured = [shorten(item, width=135, placeholder="…") for item in errors["unmeasured_errors"][:3]]
    extra = len(errors["unmeasured_errors"]) - len(unmeasured)
    item_label = "item" if extra == 1 else "items"
    chart = charts.get("image_ablation")
    mismatches = metrics.get("citation_mismatches")
    citation_note = ""
    if mismatches and not (errors["false_positives"] or errors["false_negatives"]):
        claim_ids = ", ".join(case["claim_id"] for case in mismatches)
        citation_note = (
            '<ul class="citation-note"><li>Untuned rule-6 citations · '
            f'{len(mismatches)}/{heldout["case_count"]} held-out cases lacked a clause citation '
            f'({escape(claim_ids)}). Kept untuned to avoid leakage.</li></ul>'
        )

    slide_one = f"""
      <p class="kicker">Frozen held-out evaluation · {heldout['case_count']} cases</p>
      <h1>VeriClaim — Evaluation Numbers &amp; Multimodal Ablation</h1>
      { _kpis(("Decision accuracy", _percent(heldout["decision_accuracy"])),
              ("Route accuracy", _percent(heldout["route_accuracy"])),
              ("Invalid citations", _percent(heldout["invalid_citation_rate"]))) }
      <p class="note"><strong>Development</strong> · {dev['case_count']} cases ·
      Decision accuracy {_percent(dev['decision_accuracy'])} · Route accuracy
      {_percent(dev['route_accuracy'])} · Invalid citations {_percent(dev['invalid_citation_rate'])}</p>
      <h2>Image ablation</h2>
      <p>With images, route accuracy changed by <strong>{route_delta}</strong> and decision
      accuracy by <strong>{decision_delta}</strong>. Detected
      {with_image['ablation_sensitive_caught']}/{with_image['ablation_sensitive_total']}
      ablation-sensitive cases with images and
      {without_image['ablation_sensitive_caught']}/{without_image['ablation_sensitive_total']}
      without images.</p>
      <p><strong>Held-out fraud review</strong> · Precision {_percent(fraud['precision'])} ·
      Recall {_percent(fraud['recall'])} · F1 {_percent(fraud['f1'])}</p>
      { chart.figure(max_width=560, max_height=185, caption=False) if chart else '' }
    """
    slide_two = f"""
      <p class="kicker">Held-out operating profile</p>
      <h1>Honest Limits, Cost/Latency &amp; Defense Readiness</h1>
      { _kpis(("Latency p50", _number(heldout["latency_ms"]["p50"], decimals=2) + " ms"),
              ("Latency p95", _number(heldout["latency_ms"]["p95"], decimals=2) + " ms"),
              ("API spend · " + offline, _euros(meta["api_cost_eur"]))) }
      <h2>What the referrals missed or overflagged</h2>
      { _slide_error('False positive', errors['false_positives']) }
      { _slide_error('False negative', errors['false_negatives']) }
      { citation_note }
      <h2>Synthetic scope and unmeasured errors</h2>
      <p>Synthetic SVGs use known damage markers. Real-world photo performance under glare,
      occlusion and varied camera angles remains unmeasured.</p>
      { _list(unmeasured, empty='No additional unmeasured errors recorded.') }
      { f'<p class="note">{extra} more unmeasured {item_label} in the report.</p>' if extra else '' }
      <p class="callout"><strong>Defense walkthrough</strong> · Trace a decision through its
      evidence IDs and clause text, then show a missing or unreadable estimate routed to review.</p>
    """
    return slide_one, slide_two


def _slide_html(contents: tuple[str, ...]) -> str:
    return _html(_SLIDES_TITLE, _SLIDE_CSS, "".join(
        f'<div class="slide">{body}</div>' for body in contents
    ))


def render_slides_html(metrics: dict, *, charts_dir: Path | None = None) -> str:
    """Render complete, self-contained HTML for the two defense slides."""
    return _slide_html(_slide_contents(validate_metrics(metrics), _load_charts(metrics, charts_dir)))


_A4 = pymupdf.paper_rect("a4")
_WIDESCREEN = pymupdf.Rect(0, 0, 960, 540)


def _draw_story(writer: pymupdf.DocumentWriter, story: pymupdf.Story,
                page: pymupdf.Rect, *, slide: bool) -> None:
    left, top = (36, 35) if slide else (42, 59)
    rect = pymupdf.Rect(left, top, page.width - left, page.height - 37)
    if slide:
        # The fit can scale the content down if additional notes or a chart take space.
        fit = story.fit_scale(rect, scale_min=1, scale_max=4)
        if not fit.big_enough:
            raise ValueError("Slide content exceeds the available layout space")
        scale = 1 / fit.parameter
        transform = pymupdf.Matrix(scale, 0, 0, scale, left * (1 - scale), top * (1 - scale))
        story.draw(writer.begin_page(page), transform)
        writer.end_page()
        return

    more = True
    while more:
        more, filled = story.place(rect)
        if more and filled[3] <= rect.y0:
            raise ValueError("Report content could not be placed on an A4 page")
        story.draw(writer.begin_page(page))
        writer.end_page()


def _pdf(contents: Sequence[str], *, slide: bool = False) -> bytes:
    page_rect = _WIDESCREEN if slide else _A4
    title = _SLIDES_TITLE if slide else _REPORT_TITLE
    with BytesIO() as stream:
        writer = pymupdf.DocumentWriter(stream)
        try:
            for content in contents:
                _draw_story(writer, pymupdf.Story(html=content), page_rect, slide=slide)
        finally:
            writer.close()
        with pymupdf.open(stream=stream) as pdf:
            pdf.set_metadata({"title": title, "creationDate": "", "modDate": ""})
            for i, page in enumerate(pdf, 1):
                _page_chrome(page, f"Page {i} of {len(pdf)}", slide=slide)
            return pdf.tobytes(deflate=True, no_new_id=True)


def _page_chrome(page: pymupdf.Page, page_number: str, *, slide: bool) -> None:
    bounds = page.rect
    ink = (0.20, 0.32, 0.39)
    accent = (0.07, 0.47, 0.45)
    edge = 36 if slide else 42
    page.draw_rect(pymupdf.Rect(edge, 21, edge + 31, 24), color=None, fill=accent)
    if not slide:
        page.insert_text((edge + 40, 26), "VERICLAIM  /  EVALUATION", fontsize=8, color=ink)
    baseline = bounds.height - 19
    page.draw_line((edge, baseline - 11), (bounds.width - edge, baseline - 11), color=ink, width=0.35)
    width = pymupdf.get_text_length(page_number, fontname="helv", fontsize=8)
    page.insert_text((bounds.width - edge - width, baseline), page_number, fontsize=8, color=ink)


def build_pdfs(metrics_path: Path, output_dir: Path, *, charts_dir: Path | None = None,
               write_html: bool = False) -> tuple[Path, Path]:
    """Build both PDFs and optionally save the HTML versions next to them."""
    metrics = validate_metrics(json.loads(metrics_path.read_text(encoding="utf-8")))
    charts = _load_charts(metrics, metrics_path.parent if charts_dir is None else charts_dir)
    report = _report_contents(metrics, charts)
    slides = _slide_contents(metrics, charts)
    documents = {
        f"{_REPORT_NAME}.pdf": _pdf([_report_html((section,)) for section in report]),
        f"{_SLIDES_NAME}.pdf": _pdf([_slide_html((slide,)) for slide in slides], slide=True),
    }
    if write_html:
        documents[f"{_REPORT_NAME}.html"] = _report_html(report).encode("utf-8")
        documents[f"{_SLIDES_NAME}.html"] = _slide_html(slides).encode("utf-8")
    output_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_dir) as staging:
        stage = Path(staging)
        for name, data in documents.items():
            (stage / name).write_bytes(data)
        for name in documents:
            (stage / name).replace(output_dir / name)
    return output_dir / f"{_REPORT_NAME}.pdf", output_dir / f"{_SLIDES_NAME}.pdf"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--metrics", type=Path, required=True, help="Evaluation metrics.json")
    parser.add_argument("--output-dir", type=Path, required=True, help="Directory for the report and slides")
    parser.add_argument("--charts-dir", type=Path, help="Local PNG root (default is the metrics directory)")
    parser.add_argument("--write-html", action="store_true", help="Also save both HTML documents")
    args = parser.parse_args(argv)
    try:
        files = build_pdfs(args.metrics, args.output_dir, charts_dir=args.charts_dir, write_html=args.write_html)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    for path in files:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
