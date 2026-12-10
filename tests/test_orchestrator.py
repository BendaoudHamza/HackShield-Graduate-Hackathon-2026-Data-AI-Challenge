import io
import unittest
from concurrent.futures import Future
from contextlib import redirect_stderr
from pathlib import Path

from litellm.llms.vertex_ai.common_utils import VertexAIError

from src.orchestrator import AnalysisJob, resolve_analysis_result
from src.schemas import EvidenceCandidate


class OrchestratorTests(unittest.TestCase):
    def test_reports_provider_failure_without_raising(self):
        future: Future[list[EvidenceCandidate]] = Future()
        future.set_exception(VertexAIError(503, "Service Unavailable"))
        job = AnalysisJob("image", "image", "damage.svg", Path("damage.svg"))
        error_output = io.StringIO()

        with redirect_stderr(error_output):
            result = resolve_analysis_result(job, future)

        self.assertIsNone(result)
        self.assertIn(
            "Image analysis failed for damage.svg", error_output.getvalue()
        )
        self.assertIn("503 Service Unavailable", error_output.getvalue())


if __name__ == "__main__":
    unittest.main()
