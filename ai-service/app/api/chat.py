"""
POST /chat        — full JSON response
POST /chat/stream — Server-Sent Events (token-by-token)

This endpoint depends ONLY on the AgentService abstraction.
It does NOT import any concrete class (HAgentService, LLMService, etc.).
Changing the underlying agent requires ZERO changes here.
"""

import json

from app.core.dependencies import get_agent_service
from app.schemas.request import ChatRequest
from app.schemas.response import ChatResponse, ErrorResponse
from app.services.base import AgentService
from fastapi import APIRouter, Depends
from sse_starlette.sse import EventSourceResponse

router = APIRouter(prefix="/chat", tags=["Chat"])


@router.post(
    "",
    response_model=ChatResponse,
    responses={
        429: {"model": ErrorResponse, "description": "Rate limited"},
        502: {"model": ErrorResponse, "description": "LLM provider error"},
        504: {"model": ErrorResponse, "description": "LLM timeout"},
    },
    summary="Chat with AI",
    description="Send a message and receive a complete AI response.",
)
async def chat(
    request: ChatRequest,
    agent: AgentService = Depends(get_agent_service),
) -> ChatResponse:
    conv_id = request.conversation_id or request.session_id
    result = await agent.invoke(
        message=request.message,
        model=request.model,
        temperature=request.temperature,
        product_model=request.product_model,
        session_id=request.session_id,
        conversation_id=request.conversation_id,
    )
    return ChatResponse(**result, conversation_id=conv_id)


@router.post(
    "/stream",
    summary="Chat with AI (streaming)",
    description=(
        "Server-Sent Events stream. Each event contains a single token. "
        "Events: `token` (data), `done` (end of stream), `error`."
    ),
)
async def chat_stream(
    request: ChatRequest,
    agent: AgentService = Depends(get_agent_service),
) -> EventSourceResponse:
    async def _generate():
        try:
            async for token in agent.stream(
                message=request.message,
                model=request.model,
                temperature=request.temperature,
            ):
                yield {"event": "token", "data": json.dumps({"token": token})}

            yield {"event": "done", "data": json.dumps({"status": "complete"})}

        except Exception as exc:
            yield {"event": "error", "data": json.dumps({"error": str(exc)})}

    return EventSourceResponse(_generate())
