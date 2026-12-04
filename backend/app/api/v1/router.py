"""Top-level v1 API router."""

from fastapi import APIRouter

from app.api.v1 import admin, agent, analytics, audit, auth, policies, refunds, reviews

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(auth.router)
api_v1_router.include_router(admin.router)
api_v1_router.include_router(policies.router)
api_v1_router.include_router(refunds.router)
api_v1_router.include_router(reviews.router)
api_v1_router.include_router(analytics.router)
api_v1_router.include_router(audit.router)
api_v1_router.include_router(agent.router)
