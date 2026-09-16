"""API v1 router."""

from fastapi import APIRouter

from omnexa.api.v1.routes import auth, jobs, organizations

api_router = APIRouter()

api_router.include_router(auth.router, prefix='/auth', tags=['Auth'])
api_router.include_router(organizations.router, prefix='/organizations', tags=['Organizations'])
api_router.include_router(jobs.router, prefix='/jobs', tags=['Jobs'])
