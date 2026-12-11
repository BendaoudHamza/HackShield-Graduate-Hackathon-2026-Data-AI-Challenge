# Missing attachment demonstration

This dataset contains two claims. `CLM-SYN-001` references
`attachments/CLM-SYN-001/repair-estimate.txt`, which is intentionally absent
from the dataset. The orchestrator should record the missing file in
`data/custom-test/output/errors.json`, skip that claim, then continue with
`CLM-SYN-004`.

Run from the repository root:

```bash
make run DATASET_PATH=data/custom-test OUTPUT_DIR=data/custom-test/output
```

The orchestrator reads `claims.json` and `policies.json` from that directory.
Attachment paths in `claims.json` are resolved relative to the dataset
directory.
