# Submission Checklist — Team `blackrock` (`BRANCH_blackrock`)

## Deliverables Checklist

- [x] Readable repository with clear English installation and run instructions ([README.md](README.md))
- [x] Executable prototype across all starter claims (`CLM-DEMO-001`, `CLM-SYN-001..004`) and 50 held-out multimodal claims
- [x] Strict `EvidenceStore` JSON Schema & Pydantic contract ([contracts/evidence-store.schema.json](contracts/evidence-store.schema.json))
- [x] Decisions with 3-level verified citations (`results/example-decision.json`, `results/synthetic-results.json`)
- [x] Explainable fraud-risk scoring with supporting `evidence_id` attributions (calibrated ML + cross-modal rules)
- [x] Error handling & human-review escalation (`CLM-SYN-002`, `CLM-SYN-003`, and 8/8 perturbations passed)
- [x] Rigorous evaluation protocol, metrics, and VehiDE validation (`results/benchmark-metrics.json`, `results/vehide-eval.json`)
- [x] Documented limitations, latency, cost, and challenges in the LaTeX PDF report ([report/blackrock_vericlaim_report.pdf](report/blackrock_vericlaim_report.pdf))
- [x] Zero personal data, zero API secrets, and zero VehiDE raw images committed to Git
