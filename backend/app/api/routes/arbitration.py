from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.schemas.arbitration import ArbitrationEvidenceStore, ArbitrationResult
from app.services.arbitration import arbitrate

router = APIRouter(tags=["arbitration"])


@router.post("/claims/arbitration", response_model=ArbitrationResult)
def arbitrate_claim(
    store: ArbitrationEvidenceStore, settings: Settings = Depends(get_settings),
) -> ArbitrationResult:
    return arbitrate(store, settings)
