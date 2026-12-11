from fastapi import APIRouter, Depends

from app.clients.groq_fraud_client import add_text_signal
from app.core.config import Settings, get_settings
from app.schemas.claim_evidence import ClaimEvidenceInput
from app.schemas.fraud_analysis import FraudAnalysisResult
from app.services.fraud_analysis import analyze_fraud

router = APIRouter(tags=["fraud analysis"])


@router.post("/claims/fraud-analysis", response_model=FraudAnalysisResult)
def assess_fraud(
    data: ClaimEvidenceInput, settings: Settings = Depends(get_settings),
) -> FraudAnalysisResult:
    result = analyze_fraud(data)
    if settings.groq_api_key.get_secret_value().strip():
        add_text_signal(data, result, settings)
    return result
