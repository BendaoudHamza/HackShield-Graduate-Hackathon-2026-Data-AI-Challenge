"""Policy book: a read-only index of policies keyed by identifier."""

from __future__ import annotations

import json
from pathlib import Path

from vericlaim.contracts.claim import Policy


class PolicyBook:
    """A collection of policies loaded from a JSON array."""

    def __init__(self, policies: dict[str, Policy] | None = None) -> None:
        self._policies = dict(policies or {})

    @classmethod
    def from_json(cls, path: Path) -> "PolicyBook":
        """Load a policy book from a JSON array of policy objects."""
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            raise ValueError(f"policy book must be a JSON array: {path}")
        policies: dict[str, Policy] = {}
        for entry in payload:
            policy = Policy.model_validate(entry)
            policies[policy.policy_id] = policy
        return cls(policies)

    def get(self, policy_id: str | None) -> Policy | None:
        """Resolve a policy by identifier; ``None`` when absent or unknown."""
        if not policy_id:
            return None
        return self._policies.get(policy_id)

    def __len__(self) -> int:
        return len(self._policies)
