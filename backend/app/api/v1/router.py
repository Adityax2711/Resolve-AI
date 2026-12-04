"""Top-level v1 API router."""

from fastapi import APIRouter

from app.api.v1 import agent, auth, policies, refunds

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(auth.router)
api_v1_router.include_router(policies.router)
api_v1_router.include_router(refunds.router)
api_v1_router.include_router(agent.router)
