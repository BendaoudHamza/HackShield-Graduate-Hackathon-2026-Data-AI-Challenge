from fastapi import APIRouter, Depends, HTTPException

from app.clients.groq_contract_client import GroqContractClient
from app.core.config import Settings, get_settings
from app.core.logging import logger
from app.schemas.contract_reasoning import ContractReasoningInput, ContractReasoningResult
from app.services.contract_reasoner import ContractReasoner

router = APIRouter(tags=["contract reasoning"])


@router.post("/claims/contract-reasoning", response_model=ContractReasoningResult)
def reason_about_contract(
    data: ContractReasoningInput, settings: Settings = Depends(get_settings),
) -> ContractReasoningResult:
    try:
        reasoner = ContractReasoner.from_dataset(settings.data_dir / "synthetic-dataset")
    except (OSError, ValueError) as exc:
        logger.exception("Contract corpus could not be loaded")
        raise HTTPException(status_code=503, detail="Contract corpus unavailable.") from exc
    result = reasoner.reason(data)
    if settings.groq_api_key.get_secret_value().strip() and result.citations:
        return GroqContractClient(settings).explain(data, result)
    return result
