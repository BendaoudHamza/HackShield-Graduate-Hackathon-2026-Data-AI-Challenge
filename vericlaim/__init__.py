"""VeriClaim: traceable triage and arbitration of synthetic auto insurance claims."""

import json
from pathlib import Path

__version__ = "0.1.0"

# The app's display name, in one place for Python and the web app (web/src/brand.ts reads the same file).
APP_NAME: str = json.loads((Path(__file__).with_name("brand.json")).read_text(encoding="utf-8"))["app_name"]
