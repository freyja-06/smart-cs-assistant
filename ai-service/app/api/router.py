"""
Central router — collects all sub-routers in one place.
"""

from app.api import (
    chat,
    embedding,
    health,
    ingest,
    internal_catalog,
    internal_tickets,
    metrics,
)
from fastapi import APIRouter

api_router = APIRouter()

api_router.include_router(health.router)
api_router.include_router(metrics.router)
api_router.include_router(chat.router)
api_router.include_router(chat.router, prefix="/api/v1")
api_router.include_router(embedding.router)
api_router.include_router(ingest.router)
api_router.include_router(internal_tickets.router)
api_router.include_router(internal_catalog.router)
