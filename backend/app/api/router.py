from fastapi import APIRouter

from app.api.routes.arbitration import router as arbitration_router
from app.api.routes.claims import router as claims_router
from app.api.routes.consistency_audit import router as consistency_audit_router
from app.api.routes.contract_reasoning import router as contract_reasoning_router
from app.api.routes.fraud_analysis import router as fraud_analysis_router
from app.api.routes.health import router as health_router
from app.api.routes.output_letter import router as output_letter_router
from app.api.routes.portal import router as portal_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(claims_router)
api_router.include_router(contract_reasoning_router)
api_router.include_router(fraud_analysis_router)
api_router.include_router(consistency_audit_router)
api_router.include_router(arbitration_router)
api_router.include_router(output_letter_router)
api_router.include_router(portal_router)
