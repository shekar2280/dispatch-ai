from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.security import get_current_tenant_org
from app.schemas.triage import TriageRequest, TriageResponse
from app.services.voice.triage import classify_triage_intent

router = APIRouter()


@router.post("", response_model=TriageResponse)
@router.post("/triage", response_model=TriageResponse)
async def process_triage(
    request: TriageRequest,
    org_id: UUID = Depends(get_current_tenant_org),
):
    return await classify_triage_intent(request)
