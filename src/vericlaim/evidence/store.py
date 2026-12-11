import json
from pathlib import Path
from .models import EvidenceStore
def save_evidence_store(payload: dict, path: str | Path) -> dict:
    validated=EvidenceStore.model_validate(payload)
    target=Path(path); target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(validated.model_dump(mode="json"),ensure_ascii=False,indent=2),encoding="utf-8")
    return validated.model_dump(mode="json")
