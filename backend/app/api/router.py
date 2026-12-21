from fastapi import APIRouter

from app.api.routes.agent import router as agent_router
from app.api.routes.auth import router as auth_router
from app.api.routes.dashboard import router as dashboard_router
from app.api.routes.escalations import router as escalations_router
from app.api.routes.health import router as health_router
from app.api.routes.orders import router as orders_router
from app.api.routes.policies import router as policies_router
from app.api.routes.predictions import router as predictions_router
from app.api.routes.resolutions import router as resolutions_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(predictions_router)
api_router.include_router(resolutions_router)
api_router.include_router(policies_router)
api_router.include_router(agent_router)
api_router.include_router(orders_router)
api_router.include_router(escalations_router)
api_router.include_router(dashboard_router)
