"""Run the same benchmark as the API and legacy root CLI."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evaluate import main

if __name__ == "__main__":
    main()
