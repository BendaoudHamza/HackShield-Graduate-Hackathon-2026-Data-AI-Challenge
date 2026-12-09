"""FastAPI REST service exposing VeriClaim adjudication, review queue, and evaluation."""

from vericlaim.api.app import app

__all__ = ["app"]
