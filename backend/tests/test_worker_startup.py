import os
from importlib.util import find_spec
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest


@unittest.skipUnless(os.name == "nt" and find_spec("numpy"), "Requires Windows and NumPy")
class WorkerStartupTests(unittest.TestCase):
    def test_native_import_and_shutdown_with_the_development_pipe(self):
        script = '''
from unittest.mock import patch
from backend import evidence_worker

def poll(*args, **kwargs):
    import numpy
    print("Polled with NumPy " + numpy.__version__, flush=True)

with patch.object(evidence_worker.SupabaseWorker, "from_environment"), patch.object(evidence_worker, "process_next", side_effect=poll):
    raise SystemExit(evidence_worker.main())
'''
        root = Path(__file__).resolve().parents[2]
        with TemporaryDirectory() as directory:
            log_path = Path(directory) / "worker.log"
            with log_path.open("wb") as log, subprocess.Popen(
                [sys.executable, "-u", "-c", script, "--stop-on-stdin-close"],
                cwd=root, stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT,
            ) as worker:
                try:
                    deadline = monotonic() + 25
                    while worker.poll() is None and monotonic() < deadline:
                        if "Polled with NumPy" in log_path.read_text(encoding="utf-8"):
                            break
                        sleep(0.1)
                    self.assertIn("Polled with NumPy", log_path.read_text(encoding="utf-8"))
                    worker.stdin.close()
                    self.assertEqual(worker.wait(timeout=8), 0)
                finally:
                    if worker.poll() is None:
                        worker.kill()
                        worker.wait()
