# Missing attachment demonstration

This dataset contains two claims. `CLM-SYN-001` references
`attachments/CLM-SYN-001/repair-estimate.txt`, which is intentionally absent
from the dataset. The orchestrator should record the missing file in
`data/custom-test/output/errors.json` and finish that selected claim with an
error. Select `CLM-SYN-004` separately to process the intact claim.

Run each claim from the repository root. First demonstrate the missing file:

```bash
make run CLAIM_ID=CLM-SYN-001 DATASET_PATH=data/custom-test OUTPUT_DIR=data/custom-test/output
```

Then process the intact claim separately:

```bash
make run CLAIM_ID=CLM-SYN-004 DATASET_PATH=data/custom-test OUTPUT_DIR=data/custom-test/output
```

The orchestrator reads `claims.json` and `policies.json` from the selected
dataset. Attachment paths are resolved relative to that directory.
