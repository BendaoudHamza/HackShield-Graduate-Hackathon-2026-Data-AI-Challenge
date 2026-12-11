"""Reproducible offline evaluation tooling for VeriClaim.

Strictly read-only with respect to organizer datasets, contracts, and model weights.
Separates ground-truth metrics (marked ``not_evaluated`` when labels are absent),
controlled synthetic benchmarks, smoke observations, and operational timings.
"""
