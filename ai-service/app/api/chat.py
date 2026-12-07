import asyncio
import json
import logging
import time

from app.config import Settings, get_settings
from app.core.dependencies import get_agent_service
from app.core.llm_errors import LLMProviderError
from app.core.metrics import metrics_collector
from app.core.service_auth import matches_bearer
from app.core.telemetry import (
    format_server_timing,
    get_current_spans,
    get_spans_summary,
)
from app.schemas.request import ChatRequest
from app.schemas.response import ChatResponse, ErrorResponse
from app.services.base import AgentService, AgentStreamMetadata
from fastapi import APIRouter, Depends, Request, Response
from sse_starlette.sse import EventSourceResponse

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/chat", tags=["Chat"])


@router.post(
    "",
    response_model=ChatResponse,
    responses={
        429: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
        504: {"model": ErrorResponse},
    },
)
async def chat(
    request: ChatRequest,
    response: Response,
    agent: AgentService = Depends(get_agent_service),
) -> ChatResponse:
    result = await agent.invoke(
        message=request.message or request.query or "",
        history=request.history,
        model=request.model,
        temperature=request.temperature,
        product_model=request.product_model,
        session_id=request.session_id,
        conversation_id=request.conversation_id,
    )
    conversation_id = request.conversation_id or request.session_id
    timing_summary = get_spans_summary()
    latency_ms = result.get("latency_ms", 0.0)
    timing = dict(timing_summary)
    if "total" not in timing and latency_ms > 0:
        timing["total"] = latency_ms
    if timing:
        response.headers["Server-Timing"] = format_server_timing(timing)
    metrics_collector.record_chat_request(
        latency_seconds=latency_ms / 1000.0, spans=get_current_spans()
    )
    return ChatResponse(
        **result, conversation_id=conversation_id, timing=timing_summary or None
    )


@router.post("/stream", summary="Chat with AI (streaming)")
async def chat_stream(  # noqa: C901
    request: ChatRequest,
    http_request: Request,
    agent: AgentService = Depends(get_agent_service),
    settings: Settings = Depends(get_settings),
) -> EventSourceResponse:
    trusted_backend = http_request.scope[
        "route"
    ].path == "/api/v1/chat/stream" and matches_bearer(
        http_request.headers.get("Authorization", ""),
        settings.ticket_dispatch_secret.get_secret_value(),
    )

    async def generate():
        started = time.perf_counter()
        first_token: float | None = None
        token_count = 0
        try:
            async for item in agent.stream(
                message=request.message or request.query or "",
                history=request.history,
                model=request.model,
                temperature=request.temperature,
                product_model=request.product_model,
                conversation_id=request.conversation_id,
            ):
                if isinstance(item, AgentStreamMetadata):
                    events = (
                        (
                            "citation",
                            "safety_warning",
                            "suggested_action",
                            "mcp_tool_logs",
                        )
                        if trusted_backend
                        else ("citation", "safety_warning")
                    )
                    for event in events:
                        if event in item.events:
                            yield {
                                "event": event,
                                "data": json.dumps(
                                    item.events[event], ensure_ascii=False
                                ),
                            }
                    continue
                if first_token is None:
                    first_token = time.perf_counter()
                token_count += 1
                yield {
                    "event": "token",
                    "data": json.dumps(
                        {"content": item, "token": item}, ensure_ascii=False
                    ),
                }

            total = round((time.perf_counter() - started) * 1000, 1)
            ttft = round(((first_token or time.perf_counter()) - started) * 1000, 1)
            logger.info(
                "Chat stream completed",
                extra={
                    "request_id": getattr(http_request.state, "request_id", None),
                    "conversation_id": request.conversation_id or request.session_id,
                    "ttft_ms": ttft,
                    "stream_total_ms": total,
                    "token_count": token_count,
                },
            )
            yield {
                "event": "timing",
                "data": json.dumps(
                    {"ttft": ttft, "stream_total": total, "token_count": token_count}
                ),
            }
            yield {"event": "done", "data": json.dumps({"status": "completed"})}
        except asyncio.CancelledError:
            raise
        except (LLMProviderError, TimeoutError) as exc:
            failure = (
                exc
                if isinstance(exc, LLMProviderError)
                else LLMProviderError("LLM_TIMEOUT")
            )
            logger.error(
                "Chat stream provider failure",
                extra={
                    "error_code": failure.code,
                    "exception_type": type(failure).__name__,
                    "retryable": failure.retryable,
                },
            )
            yield {
                "event": "error",
                "data": json.dumps(
                    {"message": str(failure), "code": failure.code}, ensure_ascii=False
                ),
            }
        except Exception:
            logger.exception("Chat stream failed")
            yield {
                "event": "error",
                "data": json.dumps(
                    {"message": "Dịch vụ AI không thể hoàn tất lượt chat."}
                ),
            }

    return EventSourceResponse(generate())
