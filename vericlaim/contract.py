"""Turn the clauses of a Markdown policy into contract evidences."""

from pathlib import Path
import re


HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
CLAUSE_HEADING = re.compile(r"^Clause\s+(C-\d+)\s*[-–—:]\s*(.*)$")


def load_contract_evidence(path: Path) -> dict[str, dict]:
    """Return one contract evidence per clause, keyed by clause id (C-01, ...).

    Each clause is a Markdown section whose heading reads
    ``## Clause C-01 - Title``; its text runs until the next heading.
    Raises ValueError for an empty clause, a duplicate id or a contract
    without any clause.
    """
    path = Path(path)
    lines = path.read_text(encoding="utf-8-sig").splitlines()

    sections = []  # [clause_id, title, body_lines]
    current = None
    for number, line in enumerate(lines, start=1):
        heading = HEADING.match(line)
        if heading is None:
            if current is not None:
                current[2].append(line)
            continue

        current = None
        text = heading.group(2)
        if not re.match(r"clause\b", text, re.IGNORECASE):
            continue
        clause = CLAUSE_HEADING.match(text)
        if clause is None:
            raise ValueError(f"{path.name}:{number}: malformed clause heading: {text!r}")
        current = [clause.group(1), clause.group(2).strip(), []]
        sections.append(current)

    if not sections:
        raise ValueError(f"{path.name}: the contract contains no clause.")

    source = f"contracts/{path.name}"
    evidences = {}
    for clause_id, title, body in sections:
        if clause_id in evidences:
            raise ValueError(f"{path.name}: duplicate clause id {clause_id}.")
        text = " ".join(" ".join(body).split())
        if not title:
            raise ValueError(f"{path.name}: clause {clause_id} has no title.")
        if not text:
            raise ValueError(f"{path.name}: clause {clause_id} is empty.")
        evidences[clause_id] = {
            "evidence_id": f"ev-contract-{clause_id.lower()}",
            "source_type": "contract",
            "source_ref": f"{source}#{clause_id}",
            "claim": text,
            "confidence": 1.0,
            "attributes": {"clause_id": clause_id, "title": title},
        }
    return evidences
