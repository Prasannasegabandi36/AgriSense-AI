from fastapi import APIRouter

from app.api.routes import ai_chat, auth, disease_detection, farms, health, reports

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(farms.router)
api_router.include_router(reports.router)
api_router.include_router(disease_detection.router)
api_router.include_router(ai_chat.router)
