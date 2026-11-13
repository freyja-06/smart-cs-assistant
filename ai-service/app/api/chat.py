"""
POST /chat        — full JSON response
POST /chat/stream — Server-Sent Events (token-by-token)

This endpoint depends ONLY on the AgentService abstraction.
It does NOT import any concrete class (HAgentService, LLMService, etc.).
Changing the underlying agent requires ZERO changes here.
"""

import json
import time

from app.core.dependencies import get_agent_service
from app.core.metrics import metrics_collector
from app.core.telemetry import (
    format_server_timing,
    get_current_spans,
    get_spans_summary,
)
from app.schemas.request import ChatRequest
from app.schemas.response import ChatResponse, ErrorResponse
from app.services.base import AgentService
from fastapi import APIRouter, Depends, Response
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
    response: Response,
    agent: AgentService = Depends(get_agent_service),
) -> ChatResponse:
    conv_id = request.conversation_id or request.session_id
    result = await agent.invoke(
        message=request.message,
        history=request.history,
        model=request.model,
        temperature=request.temperature,
        product_model=request.product_model,
        session_id=request.session_id,
        conversation_id=request.conversation_id,
    )

    timing_summary = get_spans_summary()
    spans = get_current_spans()

    latency_ms = result.get("latency_ms", 0.0)
    timing_with_total = dict(timing_summary)
    if "total" not in timing_with_total and latency_ms > 0:
        timing_with_total["total"] = latency_ms

    if timing_with_total:
        response.headers["Server-Timing"] = format_server_timing(timing_with_total)

    # Record metrics
    metrics_collector.record_chat_request(
        latency_seconds=latency_ms / 1000.0,
        spans=spans,
    )

    return ChatResponse(
        **result,
        conversation_id=conv_id,
        timing=timing_summary if timing_summary else None,
    )


@router.post(
    "/stream",
    summary="Chat with AI (streaming)",
    description=(
        "Server-Sent Events stream. Each event contains a single token. "
        "Events: `token` (data), `timing` (latency breakdown & TTFT), `done` (end of stream), `error`."
    ),
)
async def chat_stream(
    request: ChatRequest,
    response: Response,
    agent: AgentService = Depends(get_agent_service),
) -> EventSourceResponse:
    # Any pre-stream timing can be placed in response headers before streaming starts
    pre_spans = get_spans_summary()
    if pre_spans:
        response.headers["Server-Timing"] = format_server_timing(pre_spans)

    async def _generate():
        start_time = time.perf_counter()
        first_token_time: float | None = None
        token_count = 0

        try:
            async for token in agent.stream(
                message=request.message,
                history=request.history,
                model=request.model,
                temperature=request.temperature,
                product_model=request.product_model,
            ):
                if first_token_time is None:
                    first_token_time = time.perf_counter()
                token_count += 1
                yield {
                    "event": "token",
                    "data": json.dumps({"content": token, "token": token}),
                }

            total_stream_dur_ms = round((time.perf_counter() - start_time) * 1000, 1)
            ttft_ms = (
                round((first_token_time - start_time) * 1000, 1)
                if first_token_time is not None
                else total_stream_dur_ms
            )

            timing_data = {
                "ttft": ttft_ms,
                "stream_total": total_stream_dur_ms,
                "token_count": token_count,
            }
            # Include any graph or tool spans recorded in current async context
            for name, dur in get_spans_summary().items():
                if name not in timing_data:
                    timing_data[name] = dur

            # Emit final timing event before done
            yield {
                "event": "timing",
                "data": json.dumps(timing_data),
            }

            # Emit final done event to signal completion to backend and client
            yield {"event": "done", "data": json.dumps({"status": "completed"})}

        except Exception as exc:
            yield {"event": "error", "data": json.dumps({"error": str(exc)})}

    return EventSourceResponse(_generate())
