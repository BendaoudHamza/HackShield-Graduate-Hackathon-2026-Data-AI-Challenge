"""Shared test setup.

Point the API's saved run history at a throwaway folder *before* any test imports the app,
so running the suite never touches the developer's real review queue in .vericlaim_runs/.
"""

from __future__ import annotations

import os
import tempfile

os.environ.setdefault("VERICLAIM_RUNS_DIR", tempfile.mkdtemp(prefix="vericlaim-test-runs-"))
