"""Async graph nodes wrapping all seven deterministic pipeline layers."""

import asyncio
import logging
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Callable

from app.config import Settings
from app.core.llm_errors import normalize_llm_exception
from app.core.telemetry import trace_span
from app.services.agents.llm_factory import _create_llm
from app.services.base import BaseEmbeddingService
from app.services.catalog.source_selector import select_catalog_sources
from app.services.document_catalog import DocumentCatalogCache
from app.services.entity_resolution.entity_resolver import resolve_entities
from app.services.evidence.citation_builder import (
    build_mcp_tool_logs,
    build_ticket_suggestion,
)
from app.services.evidence.evidence_builder import build_evidence_items
from app.services.evidence.evidence_validator import validate_evidence_bundle
from app.services.orchestration.decision_engine import decide_strategy
from app.services.orchestration.prompt_builder import build_synthesizer_messages
from app.services.orchestration.state import (
    QueryState,
    QueryStrategy,
    RetrievalRequest,
)
from app.services.orchestration.templates import render_template_response
from app.services.query_engine.conversation_resolver import (
    resolve_conversation_context,
)
from app.services.query_engine.entity_extractor import extract_entities
from app.services.query_engine.input_processor import process_input
from app.services.query_engine.intent_classifier import classify_intent
from app.services.query_engine.query_decomposer import decompose_query
from app.services.retrieval.retriever import execute_retrieval_requests
from langgraph.config import get_stream_writer

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PipelineDependencies:
    settings: Settings
    catalog_cache: DocumentCatalogCache
    embedding_service: BaseEmbeddingService
    session_factory: Callable[[], Any]
    llm_factory: Callable[..., Any] = _create_llm


_ACTIVE_DEPENDENCIES: ContextVar[PipelineDependencies | None] = ContextVar(
    "phase4_pipeline_dependencies", default=None
)


def activate_dependencies(deps: PipelineDependencies):
    return _ACTIVE_DEPENDENCIES.set(deps)


def deactivate_dependencies(token) -> None:
    try:
        _ACTIVE_DEPENDENCIES.reset(token)
    except ValueError:
        # Async-generator finalization may run in a different context when a
        # caller stops streaming early. Clear the binding defensively.
        _ACTIVE_DEPENDENCIES.set(None)


def _context(runtime: Any) -> Any:
    return getattr(runtime, "context", None)


def _tuning(deps: PipelineDependencies):
    return deps.settings.pipeline_tuning


def _write_custom(payload: dict[str, Any]) -> None:
    try:
        get_stream_writer()(payload)
    except Exception:
        # ainvoke and direct node calls have no custom stream writer
        return


def _extract_text_delta(message: Any) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text") or ""))
        return "".join(parts)
    return ""


def _extract_usage(chunks: list[Any]) -> dict[str, Any] | None:
    for chunk in reversed(chunks):
        usage = getattr(chunk, "usage_metadata", None)
        if isinstance(usage, dict) and usage:
            return dict(usage)
        metadata = getattr(chunk, "response_metadata", None) or {}
        token_usage = metadata.get("token_usage") or metadata.get("usage")
        if isinstance(token_usage, dict) and token_usage:
            return dict(token_usage)
    return None


def _model_name(llm: Any, chunks: list[Any], settings: Settings) -> str:
    for chunk in reversed(chunks):
        metadata = getattr(chunk, "response_metadata", None) or {}
        value = metadata.get("model_name") or metadata.get("model")
        if value:
            return str(value)
    for attr in ("model_name", "model"):
        value = getattr(llm, attr, None)
        if isinstance(value, str) and value:
            return value
    return (
        settings.other_model
        if settings.llm_provider.lower() != "ollama"
        else settings.ollama_model
    )


async def _collect_llm_stream(
    llm: Any, messages: list[dict[str, str]], settings: Settings
) -> list[Any]:
    attempts = settings.llm_max_retries + 1
    for attempt in range(attempts):
        chunks: list[Any] = []
        try:
            async with asyncio.timeout(settings.llm_timeout):
                async for chunk in llm.astream(messages):
                    chunks.append(chunk)
            return chunks
        except Exception as exc:
            failure = normalize_llm_exception(exc)
            if (
                chunks
                or failure is None
                or not failure.retryable
                or attempt == attempts - 1
            ):
                if failure is not None:
                    raise failure from None
                raise
            delay = failure.retry_after
            if delay is None:
                delay = min(
                    settings.llm_retry_max_delay,
                    settings.llm_retry_backoff * (2**attempt),
                )
            await asyncio.sleep(delay)
    raise AssertionError("LLM attempt loop did not run")


async def input_processor_node(state: QueryState, runtime: Any) -> dict[str, Any]:
    async with trace_span("input_process", {"trace_id": state.trace_id}):
        return process_input(
            state, max_chars=_tuning(_deps_from_runtime(runtime)).max_query_chars
        )


def _deps_from_runtime(runtime: Any) -> PipelineDependencies:
    deps = _ACTIVE_DEPENDENCIES.get()
    if deps is None:
        deps = getattr(runtime, "deps", None)
    if deps is None:
        deps = getattr(runtime, "_pipeline_dependencies", None)
    if deps is None:
        raise RuntimeError("PipelineDependencies are not bound to the graph runtime")
    return deps


async def query_analyzer_node(state: QueryState, runtime: Any) -> dict[str, Any]:
    deps = _deps_from_runtime(runtime)
    tuning = _tuning(deps)
    async with trace_span("query_analyze", {"trace_id": state.trace_id}):
        index = deps.catalog_cache.get_memory_index()
        entities = extract_entities(
            state.raw_query,
            state.normalized_query,
            explicit_product_model=state.explicit_product_model,
            catalog_index=index,
        )
        classified = classify_intent(state.normalized_query, entities)
        analyzed = state.model_copy(
            update={
                "intent": classified.intent,
                "secondary_intents": classified.secondary_intents,
                "extracted_brands": entities.brands,
                "extracted_models": entities.models,
                "extracted_error_codes": entities.error_codes,
                "extracted_doc_types": entities.doc_types,
            }
        )
        conversation = resolve_conversation_context(
            analyzed,
            history_window=tuning.conversation_history_window,
            catalog_index=index,
        )
        intent = conversation.intent or classified.intent
        confidence = state.confidence.model_copy(
            update={"intent_confidence": classified.confidence}
        )
        return {
            "intent": intent,
            "secondary_intents": classified.secondary_intents,
            "extracted_brands": conversation.extracted_brands or entities.brands,
            "extracted_models": conversation.extracted_models or entities.models,
            "extracted_error_codes": (
                conversation.extracted_error_codes or entities.error_codes
            ),
            "extracted_doc_types": entities.doc_types,
            "resolved_from_history": conversation.resolved_from_history,
            "history_ambiguity_flag": conversation.history_ambiguity_flag,
            "requires_clarification": conversation.requires_clarification,
            "clarification_reason": conversation.clarification_reason,
            "clarification_candidates": conversation.clarification_candidates,
            "confidence": confidence,
        }


async def entity_resolver_node(state: QueryState, runtime: Any) -> dict[str, Any]:
    deps = _deps_from_runtime(runtime)
    tuning = _tuning(deps)
    async with trace_span("entity_resolve", {"trace_id": state.trace_id}):
        updates = resolve_entities(state, deps.catalog_cache, tuning)
        candidate = state.model_copy(update=updates)
        decision = decide_strategy(candidate, tuning)
        updates.update(decision.model_dump())
        decided = candidate.model_copy(update=decision.model_dump())
        if decision.strategy in {
            QueryStrategy.ACTION_WORKFLOW,
            QueryStrategy.FALLBACK,
        }:
            updates["suggested_action"] = build_ticket_suggestion(decided)
        return updates


async def query_decomposer_node(state: QueryState, runtime: Any) -> dict[str, Any]:
    deps = _deps_from_runtime(runtime)
    tuning = _tuning(deps)
    async with trace_span("query_decompose", {"trace_id": state.trace_id}):
        tasks = decompose_query(
            state,
            max_sub_queries=tuning.max_sub_queries,
            catalog_index=deps.catalog_cache.get_memory_index(),
        )
        return {"sub_tasks": tasks}


async def catalog_selector_node(state: QueryState, runtime: Any) -> dict[str, Any]:
    deps = _deps_from_runtime(runtime)
    tuning = _tuning(deps)
    context = _context(runtime)
    tenant_scope = getattr(context, "tenant_scope", None) or state.tenant_scope
    async with trace_span("catalog_select", {"trace_id": state.trace_id}):
        tasks = list(state.sub_tasks)
        if not tasks:
            tasks = decompose_query(
                state,
                max_sub_queries=tuning.max_sub_queries,
                catalog_index=deps.catalog_cache.get_memory_index(),
            )
        warnings: list[str] = []
        confidences: list[float] = []
        selected_tasks = []
        for task in tasks:
            outcome = select_catalog_sources(
                task,
                deps.catalog_cache,
                tenant_scope=tenant_scope,
                tuning=tuning,
            )
            selected_tasks.append(
                task.model_copy(
                    update={
                        "selected_document_ids": outcome.selected_document_ids,
                        "document_types": task.document_types,
                    }
                )
            )
            warnings.extend(outcome.warnings)
            confidences.append(outcome.source_selection_confidence)
        confidence = state.confidence.model_copy(
            update={
                "source_selection_confidence": (
                    round(sum(confidences) / len(confidences), 4)
                    if confidences
                    else 0.0
                )
            }
        )
        return {
            "sub_tasks": selected_tasks,
            "source_selection_warnings": list(dict.fromkeys(warnings)),
            "confidence": confidence,
        }


def _retrieval_request(task, tuning) -> RetrievalRequest:
    return RetrievalRequest(
        sub_query_id=task.sub_query_id,
        query=task.query,
        document_ids=task.selected_document_ids,
        brand=task.brand,
        product_model=task.product_model,
        error_code=task.error_code,
        document_types=task.document_types,
        include_general_docs=task.include_general_docs,
        top_k=tuning.max_chunks_per_subquery,
        vector_weight=tuning.rrf_vector_weight,
        fts_weight=tuning.rrf_fts_weight,
    )


async def hybrid_retriever_node(state: QueryState, runtime: Any) -> dict[str, Any]:
    deps = _deps_from_runtime(runtime)
    tuning = _tuning(deps)
    async with trace_span("hybrid_retrieve", {"trace_id": state.trace_id}):
        catalog_populated = bool(deps.catalog_cache.get_memory_index().entries_by_id)
        active_tasks = (
            [task for task in state.sub_tasks if task.selected_document_ids]
            if catalog_populated
            else list(state.sub_tasks)
        )
        requests = [_retrieval_request(task, tuning) for task in active_tasks]
        if not requests:
            return {
                "raw_retrieval_results": {
                    task.sub_query_id: [] for task in state.sub_tasks
                },
                "retrieval_errors": {},
            }
        try:
            timeout_budget = (
                tuning.retrieval_timeout_seconds * tuning.retrieval_retry_attempts
            )
            async with asyncio.timeout(timeout_budget):
                outcome = await execute_retrieval_requests(
                    requests,
                    embedding_service=deps.embedding_service,
                    tuning=tuning,
                    session_factory=deps.session_factory,
                )
            merged_results = {
                task.sub_query_id: outcome.results.get(task.sub_query_id, [])
                for task in state.sub_tasks
            }
            return {
                "raw_retrieval_results": merged_results,
                "retrieval_errors": outcome.errors,
            }
        except TimeoutError:
            return {
                "raw_retrieval_results": {},
                "retrieval_errors": {
                    task.sub_query_id: "timeout" for task in state.sub_tasks
                },
            }


async def evidence_validator_node(state: QueryState, runtime: Any) -> dict[str, Any]:
    deps = _deps_from_runtime(runtime)
    tuning = _tuning(deps)
    async with trace_span("evidence_validate", {"trace_id": state.trace_id}):
        items, safety_warning = build_evidence_items(
            state.sub_tasks, state.raw_retrieval_results, tuning
        )
        bundle, sufficiency = validate_evidence_bundle(
            state, items, safety_warning, tuning
        )
        candidate = state.model_copy(
            update={
                "evidence_bundle": bundle,
                "confidence": state.confidence.model_copy(
                    update={"evidence_sufficiency": sufficiency}
                ),
            }
        )
        suggested = candidate.suggested_action or build_ticket_suggestion(candidate)
        candidate = candidate.model_copy(update={"suggested_action": suggested})
        logs = build_mcp_tool_logs(
            candidate, error_subquery_ids=set(state.retrieval_errors)
        )
        return {
            "evidence_bundle": bundle,
            "confidence": candidate.confidence,
            "suggested_action": suggested,
            "tool_logs": logs,
        }


async def template_responder_node(state: QueryState, runtime: Any) -> dict[str, Any]:
    del runtime
    answer = render_template_response(state)
    _write_custom({"type": "template_token", "content": answer})
    return {
        "final_answer": answer,
        "model_used": "deterministic-template",
        "response_mode": "template",
    }


async def fallback_template_responder_node(
    state: QueryState, runtime: Any
) -> dict[str, Any]:
    del runtime
    suggested = state.suggested_action or build_ticket_suggestion(state)
    candidate = state.model_copy(update={"suggested_action": suggested})
    answer = render_template_response(candidate)
    _write_custom({"type": "template_token", "content": answer})
    logs = build_mcp_tool_logs(
        candidate, error_subquery_ids=set(state.retrieval_errors)
    )
    return {
        "final_answer": answer,
        "model_used": "deterministic-template",
        "response_mode": "template",
        "suggested_action": suggested,
        "tool_logs": logs,
    }


async def answer_synthesizer_node(state: QueryState, runtime: Any) -> dict[str, Any]:
    deps = _deps_from_runtime(runtime)
    async with trace_span("llm_synthesize", {"trace_id": state.trace_id}):
        messages = build_synthesizer_messages(state)
        llm = deps.llm_factory(
            deps.settings,
            model=state.requested_model,
            temperature=state.requested_temperature,
        )
        chunks = await _collect_llm_stream(llm, messages, deps.settings)
        answer = "".join(_extract_text_delta(chunk) for chunk in chunks)
        if not answer.strip():
            answer = (
                "Mình chưa thể tổng hợp câu trả lời từ bằng chứng hiện có. "
                "Bạn vui lòng thử lại hoặc tạo phiếu hỗ trợ kỹ thuật."
            )
            _write_custom({"type": "template_token", "content": answer})
        return {
            "final_answer": answer,
            "model_used": _model_name(llm, chunks, deps.settings),
            "usage": _extract_usage(chunks),
            "response_mode": "llm_stream",
        }
