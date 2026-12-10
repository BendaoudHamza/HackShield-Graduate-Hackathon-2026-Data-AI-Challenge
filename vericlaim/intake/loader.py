"""Read claim and policy files from disk. No validation beyond "is this JSON of the right shape"."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from vericlaim.config import DATA_DIR, REPO_ROOT
from vericlaim.models.claim import Policy

DEFAULT_POLICIES_PATH = DATA_DIR / "synthetic-dataset" / "policies.json"


class ClaimFileError(ValueError):
    """A claim file cannot be read or is not JSON holding a claim object or a list of claims."""


class PolicyFileError(ValueError):
    """The policy reference file is unreadable or invalid. This is a setup error, not a claim error."""


@dataclass(frozen=True)
class RawClaim:
    """One claim as read from disk, before normalisation."""

    data: Any
    base_dir: Path  # directory that relative attachment paths are resolved against
    source_ref: str  # e.g. "data/synthetic-dataset/claims.json#/1"


def display_path(path: Path) -> str:
    """Repo-relative POSIX path when possible, so references are stable across machines."""
    resolved = path.resolve()
    return resolved.relative_to(REPO_ROOT).as_posix() if resolved.is_relative_to(REPO_ROOT) else resolved.as_posix()


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_claim_file(path: str | Path) -> list[RawClaim]:
    """Load a claim file: a single claim object (sample layout) or a list of claims (synthetic layout)."""
    path = Path(path)
    try:
        data = _read_json(path)
    except OSError as exc:
        raise ClaimFileError(f"cannot read {display_path(path)}: {exc.strerror or exc}") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ClaimFileError(f"{display_path(path)} is not valid UTF-8 JSON: {exc}") from exc
    ref, base_dir = display_path(path), path.resolve().parent
    if isinstance(data, dict):
        return [RawClaim(data, base_dir, ref)]
    if isinstance(data, list):
        if not data:
            raise ClaimFileError(f"{ref} contains an empty list of claims")
        return [RawClaim(item, base_dir, f"{ref}#/{i}") for i, item in enumerate(data)]
    raise ClaimFileError(f"{ref} must contain a claim object or a list of claims, not {type(data).__name__}")


def load_policies(path: str | Path = DEFAULT_POLICIES_PATH) -> dict[str, Policy]:
    """Load the policy registry, keyed by policy_id."""
    path = Path(path)
    try:
        data = _read_json(path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PolicyFileError(f"cannot load policies from {display_path(path)}: {exc}") from exc
    if not isinstance(data, list):
        raise PolicyFileError(f"{display_path(path)} must contain a list of policies")
    policies: dict[str, Policy] = {}
    for i, item in enumerate(data):
        try:
            policy = Policy.model_validate(item)
        except ValidationError as exc:
            raise PolicyFileError(f"{display_path(path)}#/{i} is not a valid policy:\n{exc}") from exc
        if policy.policy_id in policies:
            raise PolicyFileError(f"duplicate policy_id {policy.policy_id} in {display_path(path)}")
        policies[policy.policy_id] = policy
    return policies
