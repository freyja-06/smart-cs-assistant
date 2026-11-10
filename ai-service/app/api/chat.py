"""
POST /chat        — full JSON response
POST /chat/stream — Server-Sent Events (token-by-token)

This endpoint depends ONLY on the AgentService abstraction.
It does NOT import any concrete class (HAgentService, LLMService, etc.).
Changing the underlying agent requires ZERO changes here.
"""

import json

from app.core.dependencies import get_agent_service
from app.core.metrics import metrics_collector
from app.core.telemetry import get_current_spans, get_spans_summary
from app.schemas.request import ChatRequest
from app.schemas.response import ChatResponse, ErrorResponse
from app.services.base import AgentService
from fastapi import APIRouter, Depends, Response
from sse_starlette.sse import EventSourceResponse

router = APIRouter(prefix="/chat", tags=["Chat"])


def _format_server_timing(timing_summary: dict[str, float]) -> str:
    """Format timing summary dict to standard Server-Timing header value.

    Example: `llm_round_1;dur=1250.5, mcp_tool_exec:lookup_error_code;dur=320.1, total;dur=1570.6`
    """
    entries: list[str] = []
    for metric_name, dur in timing_summary.items():
        # Replace characters not compliant with token if necessary, or preserve colon for clarity
        safe_name = metric_name.replace(" ", "_").replace(";", "_").replace(",", "_")
        entries.append(f"{safe_name};dur={dur:.1f}")
    return ", ".join(entries)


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
        response.headers["Server-Timing"] = _format_server_timing(timing_with_total)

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
