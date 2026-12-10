"""Write the SYNTHETIC labelled table used by the TabPFN fraud model.

  python eval/build_fraud_training.py   ->  data/fraud-training/synthetic_fraud_cases.csv

Replace that CSV by real labelled dossiers (same columns) to retrain without code changes.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vericlaim.fraud_ml import FEATURES, write_table  # noqa: E402

if __name__ == "__main__":
    p = write_table()
    print(f"{p} written ({len(FEATURES)} features + is_fraud)")
