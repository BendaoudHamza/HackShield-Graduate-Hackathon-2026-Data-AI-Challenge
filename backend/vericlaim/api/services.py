"""Long-lived objects shared by the API endpoints (pipeline, repository), created lazily.

Lazy creation keeps ``/health`` and the app start fast and side-effect free: the contract
retriever (possibly dense models) is built on the first claim, the database on the first
read or write.
"""

from __future__ import annotations

import threading

from fastapi import Request

from vericlaim.config import Settings
from vericlaim.orchestrator import Pipeline
from vericlaim.storage import ClaimRepository


class Services:
    """Holder of the pipeline and the repository of one app instance.

    Args:
        settings: Runtime settings.
        pipeline: Injected pipeline (tests); built from ``settings`` otherwise.
        repository: Injected repository (tests); opened at ``settings.db_path`` otherwise.
    """

    def __init__(
        self,
        settings: Settings,
        pipeline: Pipeline | None = None,
        repository: ClaimRepository | None = None,
    ) -> None:
        """Store the settings and any injected dependency."""
        self.settings = settings
        self._pipeline = pipeline
        self._repository = repository
        self._lock = threading.Lock()

    @property
    def pipeline(self) -> Pipeline:
        """The claim pipeline (created on first use)."""
        with self._lock:
            if self._pipeline is None:
                self._pipeline = Pipeline(self.settings)
            return self._pipeline

    @property
    def repository(self) -> ClaimRepository:
        """The claim repository (created on first use).

        Raises:
            vericlaim.storage.StorageError: The database cannot be opened.
        """
        with self._lock:
            if self._repository is None:
                self._repository = ClaimRepository(self.settings.db_path)
            return self._repository


def get_services(request: Request) -> Services:
    """FastAPI dependency returning the services of the running app."""
    services: Services = request.app.state.services
    return services
