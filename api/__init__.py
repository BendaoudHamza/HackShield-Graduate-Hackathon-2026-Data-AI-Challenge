"""VeriClaim web API (FastAPI): serves the Carbon front-end and wraps the existing pipeline.

No business logic lives here or in the front-end: decisions come from `vericlaim.orchestrator`
through `api/demo.py`; this package only projects them into role-specific views (client,
claims handler, technical audit) and stores handler actions in an audit log.
"""
