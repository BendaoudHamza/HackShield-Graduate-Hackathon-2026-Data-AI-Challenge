from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
SYNTHETIC = DATA / "synthetic-dataset"
CONTRACT = SYNTHETIC / "contracts/auto-policy-synthetic.md"
POLICIES = {
    item["policy_id"]: {
        **item,
        "effective_from": date.fromisoformat(item["effective_from"]),
        "effective_to": date.fromisoformat(item["effective_to"]),
        "deductible_eur": Decimal(str(item["deductible_eur"])),
    }
    for item in json.loads((SYNTHETIC / "policies.json").read_text())
}
CLAUSES = {
    code: body.strip().replace("`", "")
    for code, body in re.findall(r"^## Clause (C-\d+) - [^\n]+\n\s*([^\n]+)", CONTRACT.read_text(), re.M)
}
