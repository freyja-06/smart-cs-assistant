"""Phase 4 DeterministicAgentService: single-shot graph + streaming adapter."""

import json
import logging
import time
from typing import Any, AsyncIterator
from uuid import uuid4

from app.config import Settings
from app.core.telemetry import reset_current_spans
from app.schemas.ticket_metadata import valid_ticket_metadata
from app.services.agents.graph.nodes import (
    PipelineDependencies,
    _extract_text_delta,
    activate_dependencies,
    deactivate_dependencies,
)
from app.services.agents.graph.workflow import build_deterministic_graph
from app.services.agents.llm_factory import _create_llm
from app.services.base import AgentService, AgentStreamMetadata, BaseEmbeddingService
from app.services.document_catalog import DocumentCatalogCache
from app.services.orchestration.state import (
    PipelineRunContext,
    QueryState,
)

logger = logging.getLogger(__name__)


class DeterministicAgentService(AgentService):
    """Contract-compatible service backed by the deterministic LangGraph."""

    def __init__(
        self,
        settings: Settings,
        catalog_cache: DocumentCatalogCache | None = None,
        embedding_service: BaseEmbeddingService | None = None,
        session_factory: Any | None = None,
        llm_factory: Any | None = None,
    ) -> None:
        super().__init__(settings)
        if (
            catalog_cache is None
            or embedding_service is None
            or session_factory is None
        ):
            raise ValueError(
                "DeterministicAgentService requires catalog_cache, "
                "embedding_service, and session_factory"
            )
        self._catalog_cache = catalog_cache
        self._embedding_service = embedding_service
        self._session_factory = session_factory
        self._deps = PipelineDependencies(
            settings=settings,
            catalog_cache=catalog_cache,
            embedding_service=embedding_service,
            session_factory=session_factory,
            llm_factory=llm_factory or _create_llm,
        )
        self._graph = build_deterministic_graph(self._deps)

    def _build_initial_state_and_context(
        self,
        message: str,
        history: list[dict[str, Any]] | None = None,
        model: str | None = None,
        temperature: float | None = None,
        product_model: str | None = None,
        session_id: str | None = None,
        conversation_id: str | None = None,
        trusted_backend: bool = False,
    ) -> tuple[QueryState, PipelineRunContext]:
        trace_id = str(uuid4())
        catalog_version = self._catalog_cache.get_memory_index().version
        context = PipelineRunContext(
            trace_id=trace_id,
            conversation_id=conversation_id or session_id,
            tenant_scope="default",
            catalog_version=catalog_version,
            trusted_backend=trusted_backend,
        )
        state = QueryState(
            trace_id=trace_id,
            conversation_id=conversation_id or session_id,
            tenant_scope=context.tenant_scope,
            catalog_version=catalog_version,
            trusted_backend=trusted_backend,
            raw_query=message,
            history=history or [],
            explicit_product_model=product_model,
            requested_model=model,
            requested_temperature=temperature,
        )
        return state, context

    async def _ensure_catalog(self) -> None:
        """Retry the backend catalog sync lazily if startup raced the backend."""
        if self._catalog_cache.get_memory_index().version is not None:
            return
        await self._catalog_cache.synchronize_from_backend(self._deps.settings)

    def _extract_validated_metadata(self, final_state: QueryState) -> dict[str, Any]:
        events: dict[str, Any] = {}
        bundle = final_state.evidence_bundle
        citations = bundle.citations if bundle else []
        if citations and valid_ticket_metadata(
            "citationEvent", {"citations": citations}
        ):
            events["citation"] = {"citations": citations}
        warning = bundle.safety_warning if bundle else None
        if warning and valid_ticket_metadata(
            "safetyWarningEvent", {"safety_warning": warning}
        ):
            events["safety_warning"] = {"safety_warning": warning}
        if final_state.suggested_action and valid_ticket_metadata(
            "upstreamDraft", final_state.suggested_action
        ):
            events["suggested_action"] = final_state.suggested_action
        logs = final_state.tool_logs
        if logs and valid_ticket_metadata("mcpToolLogsEvent", {"logs": logs}):
            events["mcp_tool_logs"] = {"logs": logs}
        return events

    async def invoke(self, message: str, **kwargs: Any) -> dict:
        started = time.perf_counter()
        await self._ensure_catalog()
        reset_current_spans()
        initial_state, run_context = self._build_initial_state_and_context(
            message,
            history=kwargs.get("history"),
            model=kwargs.get("model"),
            temperature=kwargs.get("temperature"),
            product_model=kwargs.get("product_model"),
            session_id=kwargs.get("session_id"),
            conversation_id=kwargs.get("conversation_id"),
            trusted_backend=bool(kwargs.get("trusted_backend", False)),
        )
        token = activate_dependencies(self._deps)
        try:
            raw = await self._graph.ainvoke(initial_state, context=run_context)
        finally:
            deactivate_dependencies(token)
        final_state = (
            raw if isinstance(raw, QueryState) else QueryState.model_validate(raw)
        )
        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
        logger.info(
            json.dumps(
                {
                    "event": "deterministic_pipeline_complete",
                    "trace_id": final_state.trace_id,
                    "catalog_version": final_state.catalog_version,
                    "strategy": final_state.strategy.value,
                    "evidence_status": final_state.evidence_bundle.overall_status.value,
                    "latency_ms": latency_ms,
                },
                ensure_ascii=False,
            )
        )
        return {
            "answer": final_state.final_answer,
            "model": final_state.model_used or "deterministic-template",
            "usage": final_state.usage,
            "latency_ms": latency_ms,
            "citations": final_state.evidence_bundle.citations or None,
            "safety_warning": final_state.evidence_bundle.safety_warning,
        }

    @staticmethod
    def _normalize_stream_item(item: Any) -> tuple[str, Any] | None:
        if isinstance(item, dict) and "type" in item and "data" in item:
            return str(item["type"]), item["data"]
        if isinstance(item, (tuple, list)) and len(item) == 2:
            return str(item[0]), item[1]
        return None

    async def stream(  # noqa: C901
        self, message: str, **kwargs: Any
    ) -> AsyncIterator[str | AgentStreamMetadata]:
        await self._ensure_catalog()
        reset_current_spans()
        initial_state, run_context = self._build_initial_state_and_context(
            message,
            history=kwargs.get("history"),
            model=kwargs.get("model"),
            temperature=kwargs.get("temperature"),
            product_model=kwargs.get("product_model"),
            session_id=kwargs.get("session_id"),
            conversation_id=kwargs.get("conversation_id"),
            trusted_backend=bool(kwargs.get("trusted_backend", False)),
        )
        accumulated = initial_state.model_dump()
        astream_iter = None
        token = activate_dependencies(self._deps)
        try:
            astream_iter = self._graph.astream(
                initial_state,
                context=run_context,
                stream_mode=["messages", "updates", "custom"],
            )
            async for item in astream_iter:
                normalized = self._normalize_stream_item(item)
                if normalized is None:
                    continue
                mode, payload = normalized
                if mode == "messages":
                    message_obj, metadata = payload
                    if (metadata or {}).get("langgraph_node") != "answer_synthesizer":
                        continue
                    delta = _extract_text_delta(message_obj)
                    if delta:
                        yield delta
                elif mode == "custom":
                    if (
                        isinstance(payload, dict)
                        and payload.get("type") == "template_token"
                        and payload.get("content")
                    ):
                        yield str(payload["content"])
                elif mode == "updates":
                    for node_name, update in (payload or {}).items():
                        if node_name == "__interrupt__":
                            continue
                        if isinstance(update, QueryState):
                            accumulated.update(update.model_dump())
                        elif isinstance(update, dict):
                            accumulated.update(update)
            final_state = QueryState.model_validate(accumulated)
            events = self._extract_validated_metadata(final_state)
            yield AgentStreamMetadata(events=events)
        finally:
            if astream_iter is not None:
                await astream_iter.aclose()
            deactivate_dependencies(token)
