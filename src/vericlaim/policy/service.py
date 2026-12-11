"""Deterministic policy resolution service (Stage S2A)."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

from vericlaim.policy.catalogue import (
    CATALOGUE_REVISION,
    DEFAULT_CONTRACT_PATH,
    DEFAULT_POLICIES_PATH,
    PolicyCatalogue,
    build_declared_coverages,
    build_grounded_coverage_parts,
    build_grounded_deductible,
    build_grounded_evidence_requirements,
    build_grounded_exclusions,
    compute_entry_source_revision_id,
    compute_unresolved_source_revision_id,
)
from vericlaim.policy.models import (
    ClauseSource,
    PolicyCatalogEntry,
    PolicyPackage,
    PolicyProvenance,
    PolicyValidityStatus,
    compute_text_sha256,
)
from vericlaim.schemas.claim import PolicyInfo


def get_clause(policy_package: PolicyPackage, clause_id: str) -> ClauseSource | None:
    """Return the exact ClauseSource for ``clause_id`` from a pinned PolicyPackage, or None."""
    if not isinstance(policy_package, PolicyPackage):
        raise TypeError("policy_package must be a PolicyPackage instance.")
    if not isinstance(clause_id, str) or not clause_id.strip():
        return None
    return policy_package.clauses.get(clause_id.strip())


def _inline_policy_to_entry(inline_policy: PolicyInfo) -> tuple[PolicyCatalogEntry, str]:
    """Convert a NormalizedClaim PolicyInfo into a PolicyCatalogEntry plus canonical SHA-256."""
    entry = PolicyCatalogEntry(
        policy_id=inline_policy.policy_id,
        product=inline_policy.product,
        source_policy_version=None,
        effective_from=inline_policy.effective_from,
        effective_to=inline_policy.effective_to,
        raw_coverages=tuple(inline_policy.coverages),
        deductible_eur=inline_policy.deductible_eur,
        source_ref=inline_policy.source_ref,
    )
    canonical = json.dumps(
        {
            "policy_id": inline_policy.policy_id,
            "product": inline_policy.product,
            "effective_from": (
                inline_policy.effective_from.isoformat()
                if inline_policy.effective_from is not None
                else None
            ),
            "effective_to": (
                inline_policy.effective_to.isoformat()
                if inline_policy.effective_to is not None
                else None
            ),
            "coverages": list(inline_policy.coverages),
            "deductible_eur": inline_policy.deductible_eur,
            "source_ref": inline_policy.source_ref,
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return entry, compute_text_sha256(canonical)


def _evaluate_entry_validity(
    entry: PolicyCatalogEntry, incident_date: date
) -> tuple[PolicyValidityStatus, tuple[str, ...]]:
    """Evaluate policy validity on ``incident_date`` without conflating missing dates with expiry."""
    if entry.effective_from is None or entry.effective_to is None:
        missing_bounds: list[str] = []
        if entry.effective_from is None:
            missing_bounds.append("effective_from")
        if entry.effective_to is None:
            missing_bounds.append("effective_to")
        return (
            "unknown",
            (
                f"Policy {entry.policy_id} is missing {', '.join(missing_bounds)}; "
                f"validity on {incident_date.isoformat()} cannot be established.",
            ),
        )

    if entry.effective_from <= incident_date <= entry.effective_to:
        return "in_force", ()

    return (
        "not_in_force",
        (
            f"Incident date {incident_date.isoformat()} is outside policy effective window "
            f"[{entry.effective_from.isoformat()}, {entry.effective_to.isoformat()}].",
        ),
    )


class PolicyService:
    """Deterministic service resolving policy identity, date validity, and full policy context."""

    def __init__(self, catalogue: PolicyCatalogue | None = None) -> None:
        self._catalogue = catalogue if catalogue is not None else PolicyCatalogue.from_files()

    @classmethod
    def from_files(
        cls,
        policies_path: Path | str = DEFAULT_POLICIES_PATH,
        contract_path: Path | str = DEFAULT_CONTRACT_PATH,
        *,
        catalogue_revision: str = CATALOGUE_REVISION,
    ) -> "PolicyService":
        return cls(
            PolicyCatalogue.from_files(
                policies_path=policies_path,
                contract_path=contract_path,
                catalogue_revision=catalogue_revision,
            )
        )

    @property
    def catalogue(self) -> PolicyCatalogue:
        return self._catalogue

    def get_clause(self, policy_package: PolicyPackage, clause_id: str) -> ClauseSource | None:
        """Look up an exact verbatim ClauseSource in a resolved PolicyPackage."""
        return get_clause(policy_package, clause_id)

    def resolve(
        self,
        policy_id: str,
        incident_date: date,
        *,
        inline_policy: PolicyInfo | None = None,
    ) -> PolicyPackage:
        """Resolve ``policy_id`` and ``incident_date`` into a pinned, deterministic PolicyPackage.

        - Never invokes an LLM.
        - Never silently falls back to the latest policy version.
        - Keeps resolution status separate from validity status.
        - Returns the complete applicable policy context (all coverages, exclusions,
          endorsements, deductible, evidence requirements, and clauses).
        """
        if not isinstance(policy_id, str) or not policy_id.strip():
            raise ValueError("policy_id must be a non-empty string.")
        if isinstance(incident_date, datetime) or not isinstance(incident_date, date):
            raise TypeError(
                "incident_date must be a datetime.date instance (not datetime or string)."
            )
        pid = policy_id.strip()

        if inline_policy is not None:
            if not isinstance(inline_policy, PolicyInfo):
                raise TypeError("inline_policy must be a PolicyInfo instance or None.")
            if inline_policy.policy_id.strip() != pid:
                raise ValueError(
                    f"inline_policy.policy_id ({inline_policy.policy_id!r}) does not match "
                    f"requested policy_id ({pid!r})."
                )

        entries = self._catalogue.entries_for_policy(pid)

        if not entries:
            if inline_policy is not None:
                inline_entry, inline_sha = _inline_policy_to_entry(inline_policy)
                return self._build_resolved_package_from_entry(
                    entry=inline_entry,
                    incident_date=incident_date,
                    policy_source_sha256=inline_sha,
                    extra_notes=(
                        f"Resolved from inline policy metadata ({inline_policy.source_ref}); "
                        f"policy_id {pid!r} was not found in catalogue {self._catalogue.policy_source_ref}.",
                    ),
                )
            return self._build_not_found_package(pid, incident_date)

        if len(entries) == 1:
            return self._build_resolved_package_from_entry(
                entry=entries[0],
                incident_date=incident_date,
                policy_source_sha256=self._catalogue.policy_source_sha256,
            )

        # Multiple entries exist for this policy_id: select strictly by incident_date without fallback.
        matching_dated: list[PolicyCatalogEntry] = []
        undated: list[PolicyCatalogEntry] = []
        non_matching_dated: list[PolicyCatalogEntry] = []

        for entry in entries:
            if entry.effective_from is None or entry.effective_to is None:
                undated.append(entry)
            elif entry.effective_from <= incident_date <= entry.effective_to:
                matching_dated.append(entry)
            else:
                non_matching_dated.append(entry)

        if len(matching_dated) > 1:
            return self._build_ambiguous_package(
                policy_id=pid,
                incident_date=incident_date,
                candidates=matching_dated,
                note=(
                    f"Multiple policy versions ({len(matching_dated)}) for {pid} overlap on "
                    f"incident date {incident_date.isoformat()}; refusing to select latest version."
                ),
            )

        if len(matching_dated) == 1 and not undated:
            return self._build_resolved_package_from_entry(
                entry=matching_dated[0],
                incident_date=incident_date,
                policy_source_sha256=self._catalogue.policy_source_sha256,
            )

        if undated:
            candidates = [*matching_dated, *undated]
            return self._build_ambiguous_package(
                policy_id=pid,
                incident_date=incident_date,
                candidates=candidates,
                note=(
                    f"Policy {pid} has multiple catalogue entries including {len(undated)} entry "
                    f"with missing effective dates; cannot conclusively pin version for "
                    f"{incident_date.isoformat()}."
                ),
            )

        # All entries are dated and none covers incident_date -> conclusively not_in_force, no fallback.
        windows = ", ".join(
            f"[{e.effective_from.isoformat()}..{e.effective_to.isoformat()}]"  # type: ignore[union-attr]
            for e in non_matching_dated
        )
        candidate_revs = tuple(
            compute_entry_source_revision_id(
                e, contract_source_sha256=self._catalogue.contract_source_sha256
            )
            for e in non_matching_dated
        )
        revision_id = compute_unresolved_source_revision_id(
            pid,
            contract_source_sha256=self._catalogue.contract_source_sha256,
            policy_source_sha256=self._catalogue.policy_source_sha256,
        )
        provenance = PolicyProvenance(
            policy_source_ref=f"{self._catalogue.policy_source_ref}#{pid}",
            policy_source_sha256=self._catalogue.policy_source_sha256,
            contract_source_ref=self._catalogue.contract_source_ref,
            contract_source_sha256=self._catalogue.contract_source_sha256,
            source_policy_version=None,
            source_revision_id=revision_id,
            catalogue_revision=self._catalogue.catalogue_revision,
        )
        return PolicyPackage(
            resolution_status="resolved",
            validity_status="not_in_force",
            policy_id=pid,
            incident_date=incident_date,
            product=None,
            source_policy_version=None,
            source_revision_id=revision_id,
            catalogue_revision=self._catalogue.catalogue_revision,
            effective_from=None,
            effective_to=None,
            declared_coverages=(),
            coverage_parts=(),
            exclusions=(),
            endorsements=(),
            deductible=None,
            evidence_requirements=(),
            precedence_rules=(),
            clauses=self._catalogue.clauses,
            provenance=provenance,
            resolution_notes=(
                f"No policy version for {pid} was in force on {incident_date.isoformat()} "
                f"(checked windows: {windows}); no fallback to latest version performed.",
            ),
            candidate_revisions=candidate_revs,
        )

    def _build_resolved_package_from_entry(
        self,
        *,
        entry: PolicyCatalogEntry,
        incident_date: date,
        policy_source_sha256: str | None,
        extra_notes: tuple[str, ...] = (),
    ) -> PolicyPackage:
        clauses = self._catalogue.clauses
        validity_status, validity_notes = _evaluate_entry_validity(entry, incident_date)

        declared = build_declared_coverages(
            entry.raw_coverages,
            clauses=clauses,
            contract_source_ref=self._catalogue.contract_source_ref,
        )
        coverage_parts = build_grounded_coverage_parts(declared, clauses=clauses)
        exclusions = build_grounded_exclusions(clauses=clauses)
        deductible = build_grounded_deductible(
            deductible_eur=entry.deductible_eur,
            source_ref=entry.source_ref,
            declared_coverages=declared,
            clauses=clauses,
        )
        evidence_requirements = build_grounded_evidence_requirements(clauses=clauses)

        revision_id = compute_entry_source_revision_id(
            entry, contract_source_sha256=self._catalogue.contract_source_sha256
        )
        provenance = PolicyProvenance(
            policy_source_ref=entry.source_ref,
            policy_source_sha256=policy_source_sha256,
            contract_source_ref=self._catalogue.contract_source_ref,
            contract_source_sha256=self._catalogue.contract_source_sha256,
            source_policy_version=entry.source_policy_version,
            source_revision_id=revision_id,
            catalogue_revision=self._catalogue.catalogue_revision,
        )

        return PolicyPackage(
            resolution_status="resolved",
            validity_status=validity_status,
            policy_id=entry.policy_id,
            incident_date=incident_date,
            product=entry.product,
            source_policy_version=entry.source_policy_version,
            source_revision_id=revision_id,
            catalogue_revision=self._catalogue.catalogue_revision,
            effective_from=entry.effective_from,
            effective_to=entry.effective_to,
            declared_coverages=declared,
            coverage_parts=coverage_parts,
            exclusions=exclusions,
            endorsements=entry.endorsements,
            deductible=deductible,
            evidence_requirements=evidence_requirements,
            precedence_rules=entry.precedence_rules,
            clauses=clauses,
            provenance=provenance,
            resolution_notes=(*extra_notes, *validity_notes),
            candidate_revisions=(revision_id,),
        )

    def _build_not_found_package(self, policy_id: str, incident_date: date) -> PolicyPackage:
        revision_id = compute_unresolved_source_revision_id(
            policy_id,
            contract_source_sha256=self._catalogue.contract_source_sha256,
            policy_source_sha256=self._catalogue.policy_source_sha256,
        )
        provenance = PolicyProvenance(
            policy_source_ref=self._catalogue.policy_source_ref,
            policy_source_sha256=self._catalogue.policy_source_sha256,
            contract_source_ref=self._catalogue.contract_source_ref,
            contract_source_sha256=self._catalogue.contract_source_sha256,
            source_policy_version=None,
            source_revision_id=revision_id,
            catalogue_revision=self._catalogue.catalogue_revision,
        )
        return PolicyPackage(
            resolution_status="not_found",
            validity_status="unknown",
            policy_id=policy_id,
            incident_date=incident_date,
            product=None,
            source_policy_version=None,
            source_revision_id=revision_id,
            catalogue_revision=self._catalogue.catalogue_revision,
            effective_from=None,
            effective_to=None,
            declared_coverages=(),
            coverage_parts=(),
            exclusions=(),
            endorsements=(),
            deductible=None,
            evidence_requirements=(),
            precedence_rules=(),
            clauses=self._catalogue.clauses,
            provenance=provenance,
            resolution_notes=(
                f"Policy {policy_id!r} was not found in {self._catalogue.policy_source_ref}.",
            ),
            candidate_revisions=(),
        )

    def _build_ambiguous_package(
        self,
        *,
        policy_id: str,
        incident_date: date,
        candidates: list[PolicyCatalogEntry],
        note: str,
    ) -> PolicyPackage:
        candidate_revs = tuple(
            compute_entry_source_revision_id(
                e, contract_source_sha256=self._catalogue.contract_source_sha256
            )
            for e in candidates
        )
        revision_id = compute_unresolved_source_revision_id(
            policy_id,
            contract_source_sha256=self._catalogue.contract_source_sha256,
            policy_source_sha256=self._catalogue.policy_source_sha256,
        )
        provenance = PolicyProvenance(
            policy_source_ref=f"{self._catalogue.policy_source_ref}#{policy_id}",
            policy_source_sha256=self._catalogue.policy_source_sha256,
            contract_source_ref=self._catalogue.contract_source_ref,
            contract_source_sha256=self._catalogue.contract_source_sha256,
            source_policy_version=None,
            source_revision_id=revision_id,
            catalogue_revision=self._catalogue.catalogue_revision,
        )
        return PolicyPackage(
            resolution_status="ambiguous_version",
            validity_status="unknown",
            policy_id=policy_id,
            incident_date=incident_date,
            product=None,
            source_policy_version=None,
            source_revision_id=revision_id,
            catalogue_revision=self._catalogue.catalogue_revision,
            effective_from=None,
            effective_to=None,
            declared_coverages=(),
            coverage_parts=(),
            exclusions=(),
            endorsements=(),
            deductible=None,
            evidence_requirements=(),
            precedence_rules=(),
            clauses=self._catalogue.clauses,
            provenance=provenance,
            resolution_notes=(note,),
            candidate_revisions=candidate_revs,
        )
