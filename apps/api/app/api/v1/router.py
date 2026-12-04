from fastapi import APIRouter, Depends

from app.api.v1 import auth, feedback
from app.api.v1.admin import routes as admin_routes
from app.api.v1.clinic import appointments, patients, prescriptions, team, triage, websocket
from app.api.v1.org import organization
from app.api.v1.voice import calls, telephony
from app.core.rate_limit import rate_limit_by_ip, rate_limit_tenant_requests

_TENANT_RATE_LIMIT = [Depends(rate_limit_tenant_requests)]
_IP_RATE_LIMIT = [Depends(rate_limit_by_ip)]

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["auth"], dependencies=_IP_RATE_LIMIT)
api_router.add_api_route("/me", auth.get_me, methods=["GET"], tags=["auth"], dependencies=_IP_RATE_LIMIT)

api_router.include_router(
    appointments.router,
    prefix="/appointments",
    tags=["appointments"],
    dependencies=_TENANT_RATE_LIMIT,
)
api_router.include_router(
    patients.router,
    prefix="/patients",
    tags=["patients"],
    dependencies=_TENANT_RATE_LIMIT,
)
api_router.include_router(team.router, prefix="/team", tags=["team"], dependencies=_IP_RATE_LIMIT)
api_router.include_router(
    triage.router,
    prefix="/triage",
    tags=["triage"],
    dependencies=_TENANT_RATE_LIMIT,
)
api_router.include_router(organization.router, prefix="/org", tags=["organization"])
api_router.include_router(calls.router, prefix="/calls", tags=["calls"])
api_router.include_router(telephony.router, prefix="/telephony", tags=["telephony-pstn-twilio"])
api_router.include_router(
    prescriptions.router,
    tags=["clinical"],
    dependencies=_TENANT_RATE_LIMIT,
)
api_router.include_router(admin_routes.router)
api_router.include_router(
    feedback.router,
    prefix="/feedback",
    tags=["feedback"],
    dependencies=_TENANT_RATE_LIMIT,
)
api_router.include_router(websocket.router, tags=["clinic-websocket"])
