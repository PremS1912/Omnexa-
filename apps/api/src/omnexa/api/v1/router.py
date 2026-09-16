"""API v1 router."""

from fastapi import APIRouter

from omnexa.api.v1.routes import (
    ai_gateway,
    auth,
    conversations,
    health,
    jobs,
    organizations,
)

api_router = APIRouter()

api_router.include_router(auth.router, prefix='/auth', tags=['Auth'])
api_router.include_router(
    organizations.router, prefix='/organizations', tags=['Organizations']
)
api_router.include_router(jobs.router, prefix='/jobs', tags=['Jobs'])
api_router.include_router(
    conversations.router, prefix='/conversations', tags=['Conversations']
)
api_router.include_router(
    ai_gateway.router, prefix='/gateway', tags=['AI Gateway']
)
api_router.include_router(health.router)
