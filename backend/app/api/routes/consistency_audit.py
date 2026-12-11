from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.schemas.consistency_audit import ConsistencyAuditInput, ConsistencyAuditResult
from app.services.consistency_audit import audit_consistency

router = APIRouter(tags=["consistency audit"])


@router.post("/claims/consistency-audit", response_model=ConsistencyAuditResult)
def assess_consistency(
    data: ConsistencyAuditInput, settings: Settings = Depends(get_settings),
) -> ConsistencyAuditResult:
    return audit_consistency(data, settings)
