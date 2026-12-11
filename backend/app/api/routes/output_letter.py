from fastapi import APIRouter, Depends, HTTPException

from app.core.config import Settings, get_settings
from app.schemas.arbitration import ArbitrationResult
from app.schemas.output_letter import OutputLetter
from app.services.output_letter import InvalidArbitration, draft_letter

router = APIRouter(tags=["output letter"])


@router.post("/claims/output-letter", response_model=OutputLetter)
def prepare_output_letter(
    decision: ArbitrationResult, settings: Settings = Depends(get_settings),
) -> OutputLetter:
    try:
        return draft_letter(decision, settings)
    except InvalidArbitration as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
