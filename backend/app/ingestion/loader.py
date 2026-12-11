import json
from pathlib import Path
from typing import Any


def _read_json(path: str | Path) -> Any:
    file_path = Path(path)
    contents = file_path.read_text(encoding="utf-8")

    def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {} 
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON object key {key!r} in {file_path}")
            result[key] = value
        return result

    def reject_nonstandard_constant(constant: str) -> None:
        raise ValueError(f"Non-standard JSON constant {constant!r} in {file_path}")

    try:
        return json.loads(
            contents,
            object_pairs_hook=reject_duplicate_keys,
            parse_constant=reject_nonstandard_constant,
        )
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Invalid JSON in {file_path} at line {exc.lineno}, column {exc.colno}: {exc.msg}"
        ) from exc


def load_claim(path: str | Path) -> dict[str, Any]:
    """Read one raw claim object from a UTF-8 JSON file."""
    value = _read_json(path)
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object for one claim in {path}")
    return value


def load_claims(path: str | Path) -> list[dict[str, Any]]:
    """Read a JSON array of raw claim objects from a UTF-8 file."""
    value = _read_json(path)
    if not isinstance(value, list):
        raise ValueError(f"Expected a JSON array of claims in {path}")

    for index, claim in enumerate(value):
        if not isinstance(claim, dict):
            raise ValueError(f"Expected a JSON object at claim index {index} in {path}")
    return value
