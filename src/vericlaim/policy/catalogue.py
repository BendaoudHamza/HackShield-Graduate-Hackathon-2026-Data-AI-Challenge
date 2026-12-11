"""Deterministic policy catalogue and verbatim contractual clause loader."""

from __future__ import annotations

import json
import math
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any, Sequence

from pydantic import ValidationError

from vericlaim.policy.models import (
    ClausePrecedence,
    ClauseSource,
    CoveragePart,
    DeclaredCoverage,
    DeductibleRule,
    EndorsementRule,
    EvidenceRequirement,
    ExclusionRule,
    PolicyCatalogEntry,
    PolicyCatalogueError,
    compute_bytes_sha256,
    compute_text_sha256,
)

CATALOGUE_REVISION = "vericlaim-policy-cat-2026.1"

_REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_POLICIES_PATH = _REPO_ROOT / "data" / "synthetic-dataset" / "policies.json"
DEFAULT_CONTRACT_PATH = (
    _REPO_ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
)

DEFAULT_REQUIRED_CLAUSE_IDS: tuple[str, ...] = ("C-01", "C-02", "C-03", "C-04", "C-05")

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CLAUSE_HEADING_RE = re.compile(
    r"^##\s+Clause\s+([A-Z][A-Z0-9]*-[A-Z0-9-]+)(?:\s*[-–—:]\s*(.+?))?\s*$"
)

# Explicit, documented coverage vocabulary normalization aliases.
_COVERAGE_ALIASES: dict[str, str] = {
    "collision_damage": "collision_damage",
    "collision damage": "collision_damage",
    "dommages collision": "collision_damage",
    "dommage collision": "collision_damage",
    "dommages par collision": "collision_damage",
    "theft": "theft",
    "vol": "theft",
    "glass": "glass",
    "bris de glace": "glass",
    "third_party_liability": "third_party_liability",
    "third party liability": "third_party_liability",
    "responsabilite civile": "third_party_liability",
}


def _normalize_lookup_key(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(ascii_only.lower().replace("-", " ").split())


def normalize_coverage_name(raw_name: str) -> tuple[str, bool]:
    """Normalize known coverage aliases while preserving exact traceability.

    Returns ``(canonical_name, normalized_from_alias)``.
    Unknown names are preserved verbatim (stripped) without inventing a mapping.
    """
    if not isinstance(raw_name, str) or not raw_name.strip():
        raise PolicyCatalogueError(f"Coverage identifier must be a non-empty string: {raw_name!r}")
    stripped = raw_name.strip()
    key = _normalize_lookup_key(stripped)
    canonical = _COVERAGE_ALIASES.get(key, stripped)
    return canonical, canonical != stripped


def compute_entry_source_revision_id(
    entry: PolicyCatalogEntry,
    *,
    contract_source_sha256: str,
) -> str:
    """Derive a deterministic source revision identifier from entry content and contract hash."""
    payload = {
        "policy_id": entry.policy_id,
        "product": entry.product,
        "source_policy_version": entry.source_policy_version,
        "effective_from": entry.effective_from.isoformat() if entry.effective_from else None,
        "effective_to": entry.effective_to.isoformat() if entry.effective_to else None,
        "raw_coverages": list(entry.raw_coverages),
        "deductible_eur": entry.deductible_eur,
        "source_ref": entry.source_ref,
        "endorsements": [e.model_dump() for e in entry.endorsements],
        "precedence_rules": [p.model_dump() for p in entry.precedence_rules],
        "contract_source_sha256": contract_source_sha256,
    }
    canonical_json = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    digest = compute_text_sha256(canonical_json)
    return f"src-sha256:{digest[:16]}"


def compute_unresolved_source_revision_id(
    policy_id: str,
    *,
    contract_source_sha256: str,
    policy_source_sha256: str | None = None,
) -> str:
    """Derive a deterministic revision identifier when resolution did not pin a single entry."""
    payload = {
        "policy_id": policy_id,
        "policy_source_sha256": policy_source_sha256,
        "contract_source_sha256": contract_source_sha256,
    }
    canonical_json = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    digest = compute_text_sha256(canonical_json)
    return f"src-sha256:{digest[:16]}"


def parse_policy_contract(
    contract_path: Path | str,
    *,
    required_clause_ids: Sequence[str] | None = DEFAULT_REQUIRED_CLAUSE_IDS,
) -> tuple[dict[str, ClauseSource], str, str]:
    """Parse contractual clauses verbatim from a markdown policy source document.

    Returns ``(clauses_by_id, contract_source_ref, contract_source_sha256)``.
    Raises ``PolicyCatalogueError`` on unreadable files, ambiguous headings,
    empty clause bodies, duplicate clause IDs, or missing required clauses.
    """
    path = Path(contract_path)
    source_name = path.name
    if not path.exists() or not path.is_file():
        raise PolicyCatalogueError(f"Policy contract document not found: {path}")

    try:
        raw_bytes = path.read_bytes()
    except OSError as exc:
        raise PolicyCatalogueError(f"Policy contract could not be read ({path}): {exc}") from exc

    contract_sha256 = compute_bytes_sha256(raw_bytes)
    try:
        content = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PolicyCatalogueError(f"Policy contract is not valid UTF-8 ({path}): {exc}") from exc

    clauses: dict[str, ClauseSource] = {}
    current_id: str | None = None
    current_title: str | None = None
    current_lines: list[str] = []

    def _flush_current() -> None:
        nonlocal current_id, current_title, current_lines
        if current_id is None:
            return
        # Strip only leading and trailing blank lines around the section; keep clause wording verbatim.
        start = 0
        while start < len(current_lines) and not current_lines[start].strip():
            start += 1
        end = len(current_lines)
        while end > start and not current_lines[end - 1].strip():
            end -= 1
        body = "\n".join(current_lines[start:end])
        if not body.strip():
            raise PolicyCatalogueError(
                f"Clause {current_id} in {source_name} has an empty body."
            )
        if current_id in clauses:
            raise PolicyCatalogueError(
                f"Duplicate clause_id {current_id!r} in policy contract {source_name}."
            )
        clauses[current_id] = ClauseSource(
            clause_id=current_id,
            title=current_title,
            text=body,
            source_ref=f"{source_name}#{current_id}",
            sha256=compute_text_sha256(body),
        )
        current_id = None
        current_title = None
        current_lines = []

    for line_number, line in enumerate(content.splitlines(), start=1):
        if line.startswith("## "):
            match = _CLAUSE_HEADING_RE.match(line)
            if not match:
                raise PolicyCatalogueError(
                    f"Ambiguous or unrecognized clause heading at {source_name}:{line_number}: {line!r}"
                )
            _flush_current()
            current_id = match.group(1)
            raw_title = match.group(2)
            current_title = raw_title.strip() if raw_title and raw_title.strip() else None
            continue

        if current_id is not None:
            current_lines.append(line)

    _flush_current()

    if not clauses:
        raise PolicyCatalogueError(f"No contractual clauses found in {source_name}.")

    if required_clause_ids is not None:
        missing = [cid for cid in required_clause_ids if cid not in clauses]
        if missing:
            raise PolicyCatalogueError(
                f"Policy contract {source_name} is missing required clauses: {missing}"
            )

    return clauses, source_name, contract_sha256


def _parse_optional_iso_date(value: Any, *, field_name: str, context: str) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str) or not _ISO_DATE_RE.match(value):
        raise PolicyCatalogueError(
            f"{context}: field '{field_name}' must be an ISO date YYYY-MM-DD, got {value!r}."
        )
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise PolicyCatalogueError(
            f"{context}: field '{field_name}' is not a valid calendar date: {value!r}."
        ) from exc


def _parse_non_negative_amount(value: Any, *, field_name: str, context: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PolicyCatalogueError(
            f"{context}: field '{field_name}' must be a JSON number, got {value!r}."
        )
    if not math.isfinite(value) or value < 0:
        raise PolicyCatalogueError(
            f"{context}: field '{field_name}' must be finite and >= 0, got {value!r}."
        )
    return float(value)


def load_policy_catalog_entries(
    policies_path: Path | str,
) -> tuple[tuple[PolicyCatalogEntry, ...], str, str]:
    """Load and validate policy schedule entries from a JSON file.

    Supports multiple date-ranged or versioned entries per ``policy_id``.
    Rejects invalid dates, invalid deductibles, malformed schemas, and exact duplicate entries.
    Returns ``(entries, policy_source_ref, policy_source_sha256)``.
    """
    path = Path(policies_path)
    source_name = path.name
    if not path.exists() or not path.is_file():
        raise PolicyCatalogueError(f"Policies file not found: {path}")

    try:
        raw_bytes = path.read_bytes()
    except OSError as exc:
        raise PolicyCatalogueError(f"Policies file could not be read ({path}): {exc}") from exc

    source_sha256 = compute_bytes_sha256(raw_bytes)
    try:
        raw_data = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PolicyCatalogueError(f"Malformed policies JSON ({path}): {exc}") from exc

    if not isinstance(raw_data, list):
        raise PolicyCatalogueError(f"Policies file {source_name} must contain a JSON list.")

    allowed_keys = {
        "policy_id",
        "product",
        "version",
        "source_policy_version",
        "effective_from",
        "effective_to",
        "coverage",
        "deductible_eur",
        "endorsements",
        "precedence_rules",
    }

    entries: list[PolicyCatalogEntry] = []
    seen_identities: set[tuple[str, str | None, date | None, date | None]] = set()

    for idx, item in enumerate(raw_data):
        ctx = f"{source_name}[{idx}]"
        if not isinstance(item, dict):
            raise PolicyCatalogueError(f"{ctx}: policy entry must be a JSON object.")
        unknown_keys = sorted(set(item.keys()) - allowed_keys)
        if unknown_keys:
            raise PolicyCatalogueError(
                f"{ctx}: unexpected policy fields not allowed: {unknown_keys}"
            )

        policy_id = item.get("policy_id")
        if not isinstance(policy_id, str) or not policy_id.strip():
            raise PolicyCatalogueError(f"{ctx}: missing or empty 'policy_id'.")
        policy_id = policy_id.strip()
        entry_ctx = f"{source_name}#{policy_id}"

        raw_version = item.get("source_policy_version")
        if raw_version is None:
            raw_version = item.get("version")
        elif "version" in item and item["version"] is not None and item["version"] != raw_version:
            raise PolicyCatalogueError(
                f"{entry_ctx}: conflicting 'version' and 'source_policy_version' fields."
            )
        if raw_version is not None and (not isinstance(raw_version, str) or not raw_version.strip()):
            raise PolicyCatalogueError(f"{entry_ctx}: policy version must be a non-empty string.")
        source_version = raw_version.strip() if isinstance(raw_version, str) else None

        raw_product = item.get("product")
        if raw_product is not None and (not isinstance(raw_product, str) or not raw_product.strip()):
            raise PolicyCatalogueError(f"{entry_ctx}: 'product' must be a non-empty string.")
        product = raw_product.strip() if isinstance(raw_product, str) else None

        effective_from = _parse_optional_iso_date(
            item.get("effective_from"), field_name="effective_from", context=entry_ctx
        )
        effective_to = _parse_optional_iso_date(
            item.get("effective_to"), field_name="effective_to", context=entry_ctx
        )

        raw_cov = item.get("coverage")
        if isinstance(raw_cov, str) and raw_cov.strip():
            coverages = (raw_cov.strip(),)
        elif (
            isinstance(raw_cov, list)
            and raw_cov
            and all(isinstance(c, str) and c.strip() for c in raw_cov)
        ):
            coverages = tuple(c.strip() for c in raw_cov)
        else:
            raise PolicyCatalogueError(
                f"{entry_ctx}: 'coverage' must be a non-empty string or non-empty list of strings."
            )

        deductible = _parse_non_negative_amount(
            item.get("deductible_eur"), field_name="deductible_eur", context=entry_ctx
        )

        try:
            endorsements = tuple(
                EndorsementRule.model_validate(raw_end)
                for raw_end in (item.get("endorsements") or [])
            )
            precedence_rules = tuple(
                ClausePrecedence.model_validate(raw_prec)
                for raw_prec in (item.get("precedence_rules") or [])
            )
            source_ref = (
                f"{source_name}#{policy_id}@{source_version}"
                if source_version
                else f"{source_name}#{policy_id}"
            )
            entry = PolicyCatalogEntry(
                policy_id=policy_id,
                product=product,
                source_policy_version=source_version,
                effective_from=effective_from,
                effective_to=effective_to,
                raw_coverages=coverages,
                deductible_eur=deductible,
                source_ref=source_ref,
                endorsements=endorsements,
                precedence_rules=precedence_rules,
            )
        except ValidationError as exc:
            raise PolicyCatalogueError(f"{entry_ctx}: validation failed: {exc}") from exc

        identity = (
            entry.policy_id,
            entry.source_policy_version,
            entry.effective_from,
            entry.effective_to,
        )
        if identity in seen_identities:
            raise PolicyCatalogueError(
                f"Duplicate policy entry in {source_name} for identity {identity!r}."
            )
        seen_identities.add(identity)
        entries.append(entry)

    return tuple(entries), source_name, source_sha256


def build_declared_coverages(
    raw_coverages: Sequence[str],
    *,
    clauses: dict[str, ClauseSource],
    contract_source_ref: str,
) -> tuple[DeclaredCoverage, ...]:
    """Map raw declared coverages to canonical names while flagging ungrounded coverages."""
    declared: list[DeclaredCoverage] = []
    has_c01 = "C-01" in clauses
    for raw in raw_coverages:
        canonical, from_alias = normalize_coverage_name(raw)
        grounded = canonical == "collision_damage" and has_c01
        gap_note = (
            None
            if grounded
            else (
                f"Coverage '{canonical}' is declared in the policy schedule, but no contractual "
                f"coverage wording or clause exists in {contract_source_ref}."
            )
        )
        declared.append(
            DeclaredCoverage(
                raw_name=raw.strip(),
                canonical_name=canonical,
                normalized_from_alias=from_alias,
                has_grounded_contractual_rule=grounded,
                rule_gap_note=gap_note,
            )
        )
    return tuple(declared)


def build_grounded_coverage_parts(
    declared_coverages: Sequence[DeclaredCoverage],
    *,
    clauses: dict[str, ClauseSource],
) -> tuple[CoveragePart, ...]:
    """Instantiate only contractually grounded CoverageParts; never invent rules."""
    canonical_set = {cov.canonical_name for cov in declared_coverages}
    parts: list[CoveragePart] = []
    if "collision_damage" in canonical_set and "C-01" in clauses:
        parts.append(
            CoveragePart(
                coverage_id="collision_damage",
                display_name="Collision damage",
                covered_incident_types=("collision",),
                requires_in_force_policy=True,
                requires_consistent_damage=True,
                clause_ids=("C-01",),
                description=clauses["C-01"].text,
            )
        )
    return tuple(parts)


def build_grounded_exclusions(
    *,
    clauses: dict[str, ClauseSource],
) -> tuple[ExclusionRule, ...]:
    """Instantiate contractually grounded exclusions preserving exact C-02 scope."""
    exclusions: list[ExclusionRule] = []
    if "C-02" in clauses:
        exclusions.append(
            ExclusionRule(
                exclusion_id="excl-c02-mechanical-failure-without-collision",
                applies_to_coverages=("collision_damage",),
                excluded_cause="mechanical_failure",
                requires_absence_of_insured_collision=True,
                clause_ids=("C-02",),
                description=clauses["C-02"].text,
            )
        )
    return tuple(exclusions)


def build_grounded_deductible(
    *,
    deductible_eur: float,
    source_ref: str,
    declared_coverages: Sequence[DeclaredCoverage],
    clauses: dict[str, ClauseSource],
) -> DeductibleRule | None:
    """Instantiate policy deductible rule grounded in C-05 when available."""
    if "C-05" not in clauses or not declared_coverages:
        return None
    canonical_coverages = tuple(dict.fromkeys(cov.canonical_name for cov in declared_coverages))
    return DeductibleRule(
        deductible_eur=deductible_eur,
        applies_to_coverages=canonical_coverages,
        applies_only_when_covered=True,
        requires_established_eligible_amount=True,
        clause_ids=("C-05",),
        source_ref=source_ref,
    )


def build_grounded_evidence_requirements(
    *,
    clauses: dict[str, ClauseSource],
) -> tuple[EvidenceRequirement, ...]:
    """Instantiate C-03 evidence requirements with acceptable alternatives (non-rigid)."""
    if "C-03" not in clauses:
        return ()
    return (
        EvidenceRequirement(
            requirement_id="req-c03-incident-description",
            evidence_kind="incident_description",
            description="Description of the reported incident (Clause C-03).",
            triggered_by=("all_claims",),
            blocking_for=("coverage",),
            mandatory=True,
            acceptable_alternatives=("structured_claim_form", "written_incident_declaration"),
            missing_is_not_fraud=True,
            clause_ids=("C-03",),
        ),
        EvidenceRequirement(
            requirement_id="req-c03-reasonable-damage-evidence",
            evidence_kind="reasonable_damage_evidence",
            description=(
                "Reasonable evidence substantiating the claimed damage (Clause C-03); "
                "multiple reasonable evidence categories are acceptable."
            ),
            triggered_by=("damage_claim", "collision_damage"),
            blocking_for=("coverage", "payable_amount", "fraud_confidence"),
            mandatory=True,
            acceptable_alternatives=(
                "repair_estimate",
                "corroborating_damage_image",
                "other_damage_documentation",
            ),
            missing_is_not_fraud=True,
            clause_ids=("C-03",),
        ),
    )


class PolicyCatalogue:
    """Immutable, validated in-memory catalogue of policy schedules and contractual clauses."""

    def __init__(
        self,
        *,
        entries: Sequence[PolicyCatalogEntry],
        clauses: dict[str, ClauseSource],
        policy_source_ref: str,
        policy_source_sha256: str | None,
        contract_source_ref: str,
        contract_source_sha256: str,
        catalogue_revision: str = CATALOGUE_REVISION,
    ) -> None:
        if not clauses:
            raise PolicyCatalogueError("PolicyCatalogue requires at least one ClauseSource.")
        if not policy_source_ref.strip():
            raise PolicyCatalogueError("policy_source_ref must not be empty.")
        if not contract_source_ref.strip():
            raise PolicyCatalogueError("contract_source_ref must not be empty.")
        if not catalogue_revision.strip():
            raise PolicyCatalogueError("catalogue_revision must not be empty.")

        validated_clauses: dict[str, ClauseSource] = {}
        for key, clause in clauses.items():
            if not isinstance(clause, ClauseSource):
                raise PolicyCatalogueError(f"Invalid clause object for {key!r}.")
            if key != clause.clause_id:
                raise PolicyCatalogueError(
                    f"Clause key {key!r} does not match clause_id {clause.clause_id!r}."
                )
            validated_clauses[key] = clause

        seen_identities: set[tuple[str, str | None, date | None, date | None]] = set()
        validated_entries: list[PolicyCatalogEntry] = []
        for entry in entries:
            if not isinstance(entry, PolicyCatalogEntry):
                raise PolicyCatalogueError("All catalogue entries must be PolicyCatalogEntry.")
            identity = (
                entry.policy_id,
                entry.source_policy_version,
                entry.effective_from,
                entry.effective_to,
            )
            if identity in seen_identities:
                raise PolicyCatalogueError(f"Duplicate policy entry identity: {identity!r}")
            seen_identities.add(identity)

            for end in entry.endorsements:
                unknown = [cid for cid in end.clause_ids if cid not in validated_clauses]
                if unknown:
                    raise PolicyCatalogueError(
                        f"Policy {entry.policy_id} endorsement {end.endorsement_id} references "
                        f"unknown clause IDs: {unknown}"
                    )
            validated_entries.append(entry)

        self._entries: tuple[PolicyCatalogEntry, ...] = tuple(validated_entries)
        self._clauses: dict[str, ClauseSource] = dict(validated_clauses)
        self._policy_source_ref = policy_source_ref.strip()
        self._policy_source_sha256 = policy_source_sha256
        self._contract_source_ref = contract_source_ref.strip()
        self._contract_source_sha256 = contract_source_sha256
        self._catalogue_revision = catalogue_revision.strip()

    @classmethod
    def from_files(
        cls,
        policies_path: Path | str = DEFAULT_POLICIES_PATH,
        contract_path: Path | str = DEFAULT_CONTRACT_PATH,
        *,
        required_clause_ids: Sequence[str] | None = DEFAULT_REQUIRED_CLAUSE_IDS,
        catalogue_revision: str = CATALOGUE_REVISION,
    ) -> "PolicyCatalogue":
        clauses, contract_ref, contract_sha = parse_policy_contract(
            contract_path, required_clause_ids=required_clause_ids
        )
        entries, policy_ref, policy_sha = load_policy_catalog_entries(policies_path)
        return cls(
            entries=entries,
            clauses=clauses,
            policy_source_ref=policy_ref,
            policy_source_sha256=policy_sha,
            contract_source_ref=contract_ref,
            contract_source_sha256=contract_sha,
            catalogue_revision=catalogue_revision,
        )

    @property
    def entries(self) -> tuple[PolicyCatalogEntry, ...]:
        return self._entries

    @property
    def clauses(self) -> dict[str, ClauseSource]:
        return dict(self._clauses)

    @property
    def policy_source_ref(self) -> str:
        return self._policy_source_ref

    @property
    def policy_source_sha256(self) -> str | None:
        return self._policy_source_sha256

    @property
    def contract_source_ref(self) -> str:
        return self._contract_source_ref

    @property
    def contract_source_sha256(self) -> str:
        return self._contract_source_sha256

    @property
    def catalogue_revision(self) -> str:
        return self._catalogue_revision

    def entries_for_policy(self, policy_id: str) -> tuple[PolicyCatalogEntry, ...]:
        """Return all catalogue entries matching ``policy_id`` in catalogue order."""
        key = policy_id.strip()
        return tuple(entry for entry in self._entries if entry.policy_id == key)

    def find_overlapping_entries(
        self, policy_id: str
    ) -> list[tuple[PolicyCatalogEntry, PolicyCatalogEntry]]:
        """Detect pairs of dated entries for ``policy_id`` whose validity windows overlap."""
        dated = [
            e
            for e in self.entries_for_policy(policy_id)
            if e.effective_from is not None and e.effective_to is not None
        ]
        overlaps: list[tuple[PolicyCatalogEntry, PolicyCatalogEntry]] = []
        for i in range(len(dated)):
            for j in range(i + 1, len(dated)):
                a, b = dated[i], dated[j]
                assert a.effective_from is not None and a.effective_to is not None
                assert b.effective_from is not None and b.effective_to is not None
                if a.effective_from <= b.effective_to and b.effective_from <= a.effective_to:
                    overlaps.append((a, b))
        return overlaps
