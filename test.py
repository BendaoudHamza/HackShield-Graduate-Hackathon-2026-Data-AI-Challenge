import sys
sys.path.insert(0, "src")  # On dit à Python où chercher
from vericlaim.orchestrator import build_store_for

res = build_store_for("CLM-SYN-001")
for ev in res.store.evidences:
    print(f"ID: {ev.evidence_id} | Attributes: {ev.attributes}")