"""
Central router — collects all sub-routers in one place.
"""

from fastapi import APIRouter

from app.api import chat, embedding, health

api_router = APIRouter()

api_router.include_router(health.router)
api_router.include_router(chat.router)
api_router.include_router(embedding.router)
