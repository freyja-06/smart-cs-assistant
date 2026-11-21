"""LangGraph-backed chat: run the ReAct workflow, then publish its final response."""

import asyncio
import logging
import time
from contextlib import aclosing
from typing import Any, AsyncIterator

from app.config import Settings
from app.schemas.ticket_metadata import EVENT_DEFINITIONS, valid_ticket_metadata
from app.services.agents.graph.h_agent_state import HAgentState, ProcessState
from app.services.agents.graph.workflow import build_process_graph
from app.core.llm_errors import LLMProviderError
from app.core.dependencies import get_document_catalog_cache
from app.services.agents.preflight import preflight_answer
from app.services.base import AgentService, AgentStreamMetadata
from langgraph.graph import END, START, StateGraph

logger = logging.getLogger(__name__)
CHAT_TURN_TIMEOUT_SECONDS = 60.0
NO_SOURCE_RESPONSE = (
    "Tôi không tìm thấy thông tin phù hợp trong tài liệu hỗ trợ. "
    "Bạn có thể tạo phiếu hỗ trợ để được trợ giúp thêm."
)


class HAgentService(AgentService):
    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.catalog_cache = get_document_catalog_cache()
        self.process_graph = build_process_graph(settings)
        builder = StateGraph(HAgentState)
        builder.add_node("process", self._process_node)
        builder.add_node("respond", self._respond_node)
        builder.add_edge(START, "process")
        builder.add_edge("process", "respond")
        builder.add_edge("respond", END)
        self.graph = builder.compile()

    @staticmethod
    def _preflight(message: str, kwargs: dict[str, Any]) -> str | None:
        return preflight_answer(
            message,
            has_context=bool(kwargs.get("history") or kwargs.get("product_model")),
        )

    async def _catalog_metadata(self, message: str) -> str:
        context = await self.catalog_cache.get_full_context()
        snapshot = await self.catalog_cache.get_catalog()
        logger.info(
            "Catalog context prepared",
            extra={
                "user_message": message,
                "catalog_state": await self.catalog_cache.get_state(),
                "catalog_version": snapshot.version if snapshot else None,
                "catalog_entries": len(snapshot.entries) if snapshot else 0,
                "context_chars": len(context),
                "model_candidates": [
                    entry.product_model
                    for entry in (snapshot.entries if snapshot else [])
                    if entry.product_model
                    and entry.product_model.casefold() in message.casefold()
                ][:10],
            },
        )
        return context

    async def _process_node(self, state: HAgentState) -> dict:
        metadata = dict(state.get("metadata") or {})
        metadata["current_message"] = state["message"]
        process_state: ProcessState = {"messages": [], "metadata": metadata}
        result = await self.process_graph.ainvoke(process_state)
        return {"metadata": result["metadata"]}

    async def _respond_node(self, state: HAgentState) -> dict:
        metadata = state["metadata"]
        response = metadata.get("response_content", "")
        if metadata.get("unresolved_tool_call") or not response.strip():
            raise LLMProviderError()

        events = {}
        candidates = {
            "citation": (
                {"citations": metadata["citations"]}
                if metadata.get("citations")
                else None
            ),
            "safety_warning": (
                {"safety_warning": metadata["safety_warning"]}
                if metadata.get("safety_warning")
                else None
            ),
            "suggested_action": metadata.get("suggested_action"),
            "mcp_tool_logs": (
                {"logs": metadata["mcp_tool_logs"]}
                if metadata.get("mcp_tool_logs")
                else None
            ),
        }
        for event, data in candidates.items():
            if data is not None and valid_ticket_metadata(
                EVENT_DEFINITIONS[event], data
            ):
                events[event] = data

        chunks = metadata.get("stream_chunks") or [response]
        if "citation" not in events:
            logger.warning(
                "Answer fallback: no evidence citation",
                extra={
                    "mcp_tool_error": bool(metadata.get("mcp_tool_error")),
                    "mcp_tool_logs": metadata.get("mcp_tool_logs") or [],
                    "suggested_action": bool("suggested_action" in events),
                    "response_chars": len(response),
                },
            )
            if metadata.get("mcp_tool_error") and "suggested_action" not in events:
                raise LLMProviderError("MCP_TOOL_ERROR")
            response = NO_SOURCE_RESPONSE
            chunks = [response]

        return {
            "response": response,
            "model": metadata.get("result_model", "unknown"),
            "metadata": {
                "usage": metadata.get("usage"),
                "stream_chunks": chunks,
                "events": events,
            },
        }

    async def invoke(self, message: str, **kwargs: Any) -> dict:
        start = time.perf_counter()
        if answer := self._preflight(message, kwargs):
            return {
                "answer": answer,
                "model": "preflight",
                "usage": None,
                "latency_ms": round((time.perf_counter() - start) * 1000, 1),
            }
        request_kwargs = {
            **kwargs,
            "catalog_context": await self._catalog_metadata(message),
        }
        async with asyncio.timeout(CHAT_TURN_TIMEOUT_SECONDS):
            result = await self.graph.ainvoke(
                {"message": message, "metadata": {**request_kwargs, "stream": False}}
            )
        events = result["metadata"].get("events") or {}
        citation_event = events.get("citation") or {}
        safety_event = events.get("safety_warning") or {}
        return {
            "answer": result["response"],
            "model": result["model"],
            "usage": result["metadata"]["usage"],
            "latency_ms": round((time.perf_counter() - start) * 1000, 1),
            "citations": citation_event.get("citations"),
            "safety_warning": safety_event.get("safety_warning"),
        }

    async def stream(
        self, message: str, **kwargs: Any
    ) -> AsyncIterator[str | AgentStreamMetadata]:
        if answer := self._preflight(message, kwargs):
            yield answer
            return
        final = None
        request_kwargs = {
            **kwargs,
            "catalog_context": await self._catalog_metadata(message),
        }
        async with asyncio.timeout(CHAT_TURN_TIMEOUT_SECONDS):
            async with aclosing(
                self.graph.astream(
                    {
                        "message": message,
                        "metadata": {**request_kwargs, "stream": True},
                    },
                    stream_mode="updates",
                )
            ) as updates:
                async for update in updates:
                    if "respond" in update:
                        final = update["respond"]["metadata"]
        if final is None:
            raise RuntimeError("No final assistant response")

        # The final round is only known after all possible tool calls are received.
        for chunk in final["stream_chunks"]:
            yield chunk
        yield AgentStreamMetadata(final["events"])
