"""Measurement harnesses for the extraction agents.

Nothing here runs in production. Each harness reads a labelled set, runs an agent or
detector, and writes the measurements it actually observed. Provider-backed runs are
opt-in: they call Gemini and cost money.
"""
