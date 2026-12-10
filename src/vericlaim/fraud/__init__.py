"""Explainable fraud detection module operating strictly on EvidenceStore."""

from vericlaim.fraud.fraud_aggregator import FraudAssessment, evaluate_fraud

__all__ = ["FraudAssessment", "evaluate_fraud"]
