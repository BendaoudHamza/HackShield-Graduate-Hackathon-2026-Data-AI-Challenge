"""Optional natural-language explanation writer (local LLM), behind a validator. Never decides.

Off by default: enabled with `VERICLAIM_LLM=ollama` (CLI `--llm`, toggle in the app). It rewrites
the final, already validated decision into a short explanation and a draft letter. The canonical
`decision.explanation` stays the deterministic template; the LLM text only goes to the optional
`explanation_natural` / `letter_natural` outputs.

Blindness: the LLM sees ONLY the final decision fields, the cited evidences (id, claim text, key
attributes) and the cited clause texts, like the arbiter: no raw file, no path, no ClaimInput.

Every output is validated (citation IDs, required clauses, numbers and dates, forbidden words,
DRAFT marking). A rejected output is regenerated with the reasons (at most
`MAX_REGENERATIONS` times), then the writer falls back to the template text.

Backend: Ollama's HTTP API (standard library only), temperature 0, fixed seed, 60 s timeout.
`VERICLAIM_LLM_NUM_GPU` is passed as Ollama's `num_gpu` (layers offloaded to the GPU): default
0 = CPU only, so the writer never competes with GPU training. Set it to e.g. 99 to run fully on
the GPU later.
"""

import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from vericlaim.agents.document import find_dates, parse_amount
from vericlaim.models import Clause, Decision, EvidenceStore
from vericlaim.validator import REQUIRED_CLAUSES

LLM_ENV = "VERICLAIM_LLM"
MODEL_ENV = "VERICLAIM_LLM_MODEL"
NUM_GPU_ENV = "VERICLAIM_LLM_NUM_GPU"
URL_ENV = "VERICLAIM_LLM_URL"
DEFAULT_MODEL = "qwen2.5:3b"
DEFAULT_URL = "http://localhost:11434"
TIMEOUT_S = 60
SEED = 2026
MAX_REGENERATIONS = 2

CITED_ID_RE = re.compile(r"\bev-[a-z0-9]+(?:-[a-z0-9]+)*|\bC-\d{2}\b")
# Identifiers whose digits are not facts (C-01, CLM-SYN-001, ev-..., R7_covered): removed first.
IDENTIFIER_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)+")
NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_.,-])(\d{1,3}(?:[   ]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)(?!\d)")
FORBIDDEN = [
    re.compile(p)
    for p in (r"\bfraudulent\w*", r"\bproven\b", r"\bguilty\b", r"\bfraude averee", r"\bfrauduleu\w*")
]
DRAFT_RE = re.compile(r"\b(draft|brouillon)\b")
FRENCH_WORDS = frozenset(
    [
        "le",
        "la",
        "les",
        "des",
        "du",
        "de",
        "un",
        "une",
        "et",
        "est",
        "lors",
        "sur",
        "avec",
        "au",
        "aux",
        "pour",
        "dans",
        "par",
        "choc",
        "vehicule",
        "voiture",
        "porte",
        "pare",
        "arriere",
        "avant",
        "gauche",
        "droite",
        "degats",
        "sinistre",
    ]
)
ENGLISH_WORDS = frozenset(
    [
        "the",
        "a",
        "an",
        "of",
        "and",
        "is",
        "was",
        "while",
        "on",
        "at",
        "with",
        "to",
        "in",
        "for",
        "by",
        "car",
        "vehicle",
        "door",
        "rear",
        "front",
        "left",
        "right",
        "damage",
        "impact",
        "parking",
    ]
)

Backend = Callable[[list[dict[str, str]]], str]


class BackendUnavailable(Exception):
    """The LLM backend could not be reached or did not answer (connection, timeout, HTTP error)."""


def enabled_from_env() -> bool:
    """True when `VERICLAIM_LLM=ollama`."""
    return os.environ.get(LLM_ENV, "").strip().lower() == "ollama"


def model_name() -> str:
    """Ollama model tag (`VERICLAIM_LLM_MODEL`, default qwen2.5:3b)."""
    return os.environ.get(MODEL_ENV, "").strip() or DEFAULT_MODEL


def num_gpu() -> int:
    """Layers to offload to the GPU (`VERICLAIM_LLM_NUM_GPU`); 0 (the default) means CPU only."""
    try:
        return max(0, int(os.environ.get(NUM_GPU_ENV, "0")))
    except ValueError:
        return 0


class OllamaBackend:
    """Ollama /api/chat client: JSON output, temperature 0, fixed seed, `num_gpu` layers on GPU."""

    def __init__(self, model: str | None = None, gpu_layers: int | None = None, url: str | None = None):
        self.model = model or model_name()
        self.gpu_layers = num_gpu() if gpu_layers is None else gpu_layers
        self.url = (url or os.environ.get(URL_ENV) or DEFAULT_URL).rstrip("/")

    def __call__(self, messages: list[dict[str, str]]) -> str:
        """Send the conversation, return the assistant's text; BackendUnavailable on any transport error."""
        body = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "format": "json",
            "keep_alive": "10m",
            "options": {
                "temperature": 0,
                "seed": SEED,
                "num_gpu": self.gpu_layers,
                "num_ctx": 4096,
                "num_predict": 700,
            },
        }
        req = urllib.request.Request(
            f"{self.url}/api/chat",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            raise BackendUnavailable(f"ollama unreachable or failed at {self.url}: {exc}") from exc
        content = payload.get("message", {}).get("content")
        if not isinstance(content, str):
            raise BackendUnavailable(f"ollama returned no message content: {str(payload)[:200]}")
        return content


@dataclass
class WriterResult:
    """Outcome of the writer for one claim; `to_trace()` is what trace.json records."""

    enabled: bool
    model: str | None = None
    num_gpu: int | None = None
    language: str | None = None
    attempts: int = 0
    regenerations: int = 0
    outcome: str = "disabled"  # accepted | fallback | disabled
    reasons: list[list[str]] = field(default_factory=list)  # rejection reasons per attempt
    reason: str | None = None  # why disabled or why it fell back
    latency_ms: float = 0.0
    explanation: str | None = None
    letter: str | None = None

    @property
    def accepted(self) -> bool:
        """True when the LLM text passed validation and may be shown."""
        return self.outcome == "accepted"

    def to_trace(self) -> dict[str, Any]:
        """Writer status for trace.json (the texts themselves go to decision.json / letter_natural.md)."""
        return {
            "enabled": self.enabled,
            "model": self.model,
            "num_gpu": self.num_gpu,
            "language": self.language,
            "attempts": self.attempts,
            "regenerations": self.regenerations,
            "outcome": self.outcome,
            "reasons": self.reasons,
            "reason": self.reason,
            "latency_ms": self.latency_ms,
        }


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def detect_language(store: EvidenceStore) -> str:
    """'fr' if the claimant's description reads as French, else 'en' (description from the store)."""
    texts = [
        str(e.attributes.get("text") or "")
        for e in store.evidences
        if e.source_type == "form" and "severity_words" in e.attributes
    ]
    words = re.findall(r"[a-z]+", _fold(" ".join(texts)))
    fr = sum(w in FRENCH_WORDS for w in words)
    en = sum(w in ENGLISH_WORDS for w in words)
    return "fr" if fr > en else "en"


def _key_attributes(attributes: dict[str, Any]) -> dict[str, Any]:
    """Scalars and short string lists only (no detections, boxes or long text)."""
    out: dict[str, Any] = {}
    for key, value in attributes.items():
        if isinstance(value, bool | int | float) or value is None:
            out[key] = value
        elif isinstance(value, str):
            out[key] = value[:300]
        elif isinstance(value, list) and len(value) <= 10 and all(isinstance(v, str) for v in value):
            out[key] = value
    return out


def build_input(decision: Decision, store: EvidenceStore, clauses: dict[str, Clause]) -> dict[str, Any]:
    """Everything the LLM may see: final decision fields, cited evidences, cited clause texts."""
    cited = set(decision.citations)
    return {
        "decision": {
            "claim_id": decision.claim_id,
            "decision": decision.decision,
            "route": decision.route,
            "rule_fired": decision.rule_fired,
            "eligible_amount_eur": decision.eligible_amount_eur,
            "fraud_score": decision.fraud_score,
            "fraud_risk": decision.fraud_risk,
            "risk_indicators": [{"name": s.name, "weight": s.weight} for s in decision.fraud_signals],
            "needs_human_review": decision.needs_human_review,
            "error_states": decision.error_states,
            "citations": decision.citations,
            "explanation": decision.explanation,
        },
        "evidences": [
            {"evidence_id": e.evidence_id, "claim": e.claim, "attributes": _key_attributes(e.attributes)}
            for e in store.evidences
            # ev-contract-c-0X duplicate the clause texts given below; ev-policy-* are kept.
            if e.evidence_id in cited and not e.evidence_id.startswith("ev-contract-")
        ],
        "clauses": {
            c: {"title": clauses[c].title, "text": clauses[c].text}
            for c in decision.citations
            if c in clauses
        },
    }


def _numbers(text: str) -> set[float]:
    stripped = IDENTIFIER_RE.sub(" ", text)
    values = {parse_amount(m) for m in NUMBER_RE.findall(stripped)}
    return {round(v, 2) for v in values if v is not None}


def _allowed_numbers(payload_text: str) -> tuple[set[float], set[date]]:
    dates = set(find_dates(payload_text))
    numbers = _numbers(payload_text)
    for d in dates:  # "17 novembre 2026" is allowed when 2026-11-17 is in the input
        numbers |= {float(d.day), float(d.month), float(d.year)}
    return numbers, dates


def validate_output(
    raw: str, payload: dict[str, Any], decision: Decision
) -> tuple[dict[str, str] | None, list[str]]:
    """Parse and check one LLM answer; returns (texts, reasons). Empty reasons = accepted."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None, ["the answer is not valid JSON"]
    if not isinstance(data, dict):
        return None, ["the answer is not a JSON object"]
    texts = {k: data.get(k) for k in ("explanation", "letter")}
    reasons = [
        f"'{k}' is missing or empty" for k, v in texts.items() if not isinstance(v, str) or not v.strip()
    ]
    if reasons:
        return None, reasons
    allowed_ids = set(decision.citations)
    required = REQUIRED_CLAUSES.get(decision.rule_fired, ())
    numbers, dates = _allowed_numbers(json.dumps(payload, ensure_ascii=False))
    for key, text in texts.items():
        assert isinstance(text, str)
        invented = sorted({i for i in CITED_ID_RE.findall(text) if i not in allowed_ids})
        if invented:
            reasons.append(f"{key} cites IDs that are not in the decision's citations: {', '.join(invented)}")
        missing = [c for c in required if c not in text]
        if missing:
            reasons.append(f"{key} does not cite the required clause(s) {', '.join(missing)}")
        bad_dates = sorted(d.isoformat() for d in find_dates(text) if d not in dates)
        if bad_dates:
            reasons.append(f"{key} uses dates that are not in the input: {', '.join(bad_dates)}")
        bad_numbers = sorted(n for n in _numbers(text) if n not in numbers)
        if bad_numbers:
            reasons.append(
                f"{key} uses numbers that are not in the input: {', '.join(f'{n:g}' for n in bad_numbers)}"
            )
        folded = _fold(text)
        words = sorted({m.group(0) for p in FORBIDDEN for m in p.finditer(folded)})
        if words:
            reasons.append(f"{key} uses forbidden wording: {', '.join(words)}")
    if not DRAFT_RE.search(_fold(texts["letter"] or "")):
        reasons.append("letter is not marked as a DRAFT for human review")
    return {k: v.strip() for k, v in texts.items() if isinstance(v, str)}, reasons


def _system_prompt(language: str, required: tuple[str, ...]) -> str:
    lang = "French" if language == "fr" else "English"
    draft = (
        "BROUILLON - a relire par un gestionnaire"
        if language == "fr"
        else "DRAFT - for review by a claims handler"
    )
    must = f" Always cite {', '.join(f'[{c}]' for c in required)}." if required else ""
    return (
        "You rewrite an insurance claim decision in plain language. You do not decide anything: the "
        "decision in the input is final and must not be changed.\n"
        f"Write in {lang}. Answer with a JSON object with two strings: "
        '{"explanation": "...", "letter": "..."}.\n'
        "- explanation: 3 to 5 sentences explaining the decision and why.\n"
        f'- letter: a short draft letter to the policyholder (4 to 8 sentences) that starts with "{draft}".\n'
        "- Cite evidence and clauses only with the IDs listed in decision.citations, in square brackets, "
        f"for example [ev-form-incident-date] or [C-01]. Never invent an ID.{must}\n"
        "- Use only facts, amounts and dates that appear in the input, written as in the input. Do not "
        "calculate, round or convert any number, and do not write any other number.\n"
        "- Never accuse the policyholder and never say that fraud is proven. Fraud signals are only "
        '"risk indicators". Never use the words fraudulent, proven, guilty, frauduleux or "fraude averee".'
    )


def write_natural(
    decision: Decision,
    store: EvidenceStore,
    clauses: dict[str, Clause],
    backend: Backend | None = None,
    enabled: bool | None = None,
    max_regenerations: int = MAX_REGENERATIONS,
) -> WriterResult:
    """Rewrite a final decision with the LLM; never raises, never changes the decision."""
    enabled = enabled_from_env() if enabled is None else enabled
    if not enabled:
        return WriterResult(enabled=False, reason=f"disabled ({LLM_ENV} is not 'ollama'); template text used")
    model = getattr(backend, "model", None) if backend is not None else model_name()
    backend = backend or OllamaBackend()
    language = detect_language(store)
    result = WriterResult(
        enabled=True, model=model, num_gpu=getattr(backend, "gpu_layers", None), language=language
    )
    start = time.perf_counter()
    try:
        payload = build_input(decision, store, clauses)
        required = REQUIRED_CLAUSES.get(decision.rule_fired, ())
        reminder = f"\n\nBoth texts must cite {' and '.join(f'[{c}]' for c in required)}." if required else ""
        messages = [
            {"role": "system", "content": _system_prompt(language, required)},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False, indent=1) + reminder},
        ]
        while result.attempts <= max_regenerations:
            result.attempts += 1
            raw = backend(messages)
            texts, reasons = validate_output(raw, payload, decision)
            result.reasons.append(reasons)
            if texts is not None and not reasons:
                result.outcome, result.explanation, result.letter = (
                    "accepted",
                    texts["explanation"],
                    texts["letter"],
                )
                break
            messages += [
                {"role": "assistant", "content": raw},
                {
                    "role": "user",
                    "content": "Your answer was rejected by the validator:\n- "
                    + "\n- ".join(reasons)
                    + "\nRewrite both texts, fixing every point, with the same JSON format.",
                },
            ]
        else:
            result.outcome, result.reason = "fallback", "rejected by the validator after every attempt"
    except BackendUnavailable as exc:
        result.outcome, result.reason = "fallback", str(exc)[:300]
    except Exception as exc:  # the writer must never break the pipeline
        result.outcome, result.reason = "fallback", f"writer error: {type(exc).__name__}: {exc}"[:300]
    result.regenerations = max(0, result.attempts - 1)
    result.latency_ms = round((time.perf_counter() - start) * 1000, 1)
    if not result.accepted:
        result.explanation = result.letter = None
    return result


def render_letter(decision: Decision, result: WriterResult) -> str:
    """letter_natural.md: the accepted LLM letter under a header that says how it was produced."""
    return (
        f"# Claim {decision.claim_id}: draft letter (natural language)\n\n"
        f"> DRAFT written by a local LLM ({result.model}) from the validated decision only, and checked by "
        f"the citation validator ({result.regenerations} regeneration(s)). It must be reviewed before it "
        "is sent. The canonical decision and template letter are decision.json and letter.md.\n\n"
        f"{result.letter}\n"
    )
