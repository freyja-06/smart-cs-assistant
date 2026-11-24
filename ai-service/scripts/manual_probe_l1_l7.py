"""Interactive manual probe for the deterministic L1-L7 pipeline."""

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.database import engine  # noqa: E402
from app.core.dependencies import get_embedding_service  # noqa: E402
from app.schemas.catalog import (  # noqa: E402
    CatalogOperationalCounts,
    DocumentCatalogEntry,
    DocumentCatalogSnapshot,
)
from app.schemas.ticket_metadata import valid_ticket_metadata  # noqa: E402
from app.services.catalog.source_selector import select_catalog_sources  # noqa: E402
from app.services.document_catalog import DocumentCatalogCache  # noqa: E402
from app.services.entity_resolution.alias_matcher import normalize_brand  # noqa: E402
from app.services.entity_resolution.entity_resolver import (  # noqa: E402
    resolve_entities,
)
from app.services.evidence.citation_builder import (  # noqa: E402
    build_mcp_tool_logs,
    build_ticket_suggestion,
)
from app.services.evidence.evidence_builder import build_evidence_items  # noqa: E402
from app.services.evidence.evidence_validator import (  # noqa: E402
    validate_evidence_bundle,
)
from app.services.orchestration.decision_engine import decide_strategy  # noqa: E402
from app.services.orchestration.state import (  # noqa: E402
    QueryState,
    QueryStrategy,
    RetrievalRequest,
)
from app.services.query_engine.entity_extractor import extract_entities  # noqa: E402
from app.services.query_engine.input_processor import process_input  # noqa: E402
from app.services.query_engine.intent_classifier import classify_intent  # noqa: E402
from app.services.query_engine.query_decomposer import decompose_query  # noqa: E402
from app.services.retrieval.retriever import execute_retrieval_requests  # noqa: E402


def _apply(state: QueryState, updates: dict[str, Any]) -> QueryState:
    return state.model_copy(update=updates)


async def _prepare_catalog(settings) -> DocumentCatalogCache:
    sql = text("""
        SELECT kd.id::text document_id, kd.file_name, kd.doc_type::text doc_type,
               kd.status::text status, p.manufacturer, p.model_code product_model,
               p.category::text category, COUNT(dc.id)::int total_chunks,
               COUNT(dc.id) FILTER (WHERE dc.embedding IS NOT NULL)::int indexed_chunks,
               COALESCE(ARRAY_AGG(DISTINCT dc.metadata->>'section_title')
                 FILTER (WHERE dc.metadata->>'section_title' IS NOT NULL),
                 ARRAY[]::text[]) section_titles
        FROM knowledge_documents kd LEFT JOIN products p ON p.id = kd.product_id
        LEFT JOIN document_chunks dc ON dc.document_id = kd.id
        GROUP BY kd.id, p.manufacturer, p.model_code, p.category
    """)
    async with AsyncSessionLocal() as session:
        rows = (await session.execute(sql)).mappings().all()
    if not rows:
        raise RuntimeError("PostgreSQL catalog contains no documents")
    entries = []
    for row in rows:
        ready = (
            row["status"] == "completed"
            and row["total_chunks"] > 0
            and row["indexed_chunks"] == row["total_chunks"]
        )
        entries.append(
            DocumentCatalogEntry(
                document_id=row["document_id"],
                file_name=row["file_name"],
                normalized_file_name=row["file_name"].casefold(),
                doc_type=row["doc_type"],
                manufacturer=row["manufacturer"],
                brand=row["manufacturer"] or normalize_brand(row["file_name"]),
                product_model=row["product_model"],
                category=row["category"],
                section_titles=list(row["section_titles"] or []),
                total_chunks=row["total_chunks"],
                indexed_chunks=row["indexed_chunks"],
                status=row["status"],
                retrieval_ready=ready,
            )
        )
    snapshot = DocumentCatalogSnapshot(
        version="txid:1",
        generated_at=datetime.now(timezone.utc),
        total_documents=len(entries),
        retrieval_ready_count=sum(entry.retrieval_ready for entry in entries),
        operational_counts=CatalogOperationalCounts(
            pending=sum(entry.status == "pending" for entry in entries),
            processing=sum(entry.status == "processing" for entry in entries),
            failed=sum(entry.status == "failed" for entry in entries),
        ),
        entries=entries,
    )
    cache = DocumentCatalogCache()
    await cache.accept(snapshot)
    return cache


async def probe_query(
    query: str,
    *,
    settings,
    cache: DocumentCatalogCache,
    embedding_service,
) -> dict[str, Any]:
    tuning = settings.pipeline_tuning
    state = QueryState(trace_id="manual-probe", raw_query=query)
    state = _apply(state, process_input(state, max_chars=tuning.max_query_chars))
    extracted = extract_entities(
        state.raw_query,
        state.normalized_query,
        explicit_product_model=state.explicit_product_model,
        catalog_index=cache.get_memory_index(),
    )
    state = _apply(
        state,
        {
            "extracted_brands": extracted.brands,
            "extracted_models": extracted.models,
            "extracted_error_codes": extracted.error_codes,
            "extracted_doc_types": extracted.doc_types,
        },
    )
    classified = classify_intent(state.normalized_query, extracted)
    state = _apply(
        state,
        {
            "intent": classified.intent,
            "secondary_intents": classified.secondary_intents,
            "confidence": state.confidence.model_copy(
                update={"intent_confidence": classified.confidence}
            ),
        },
    )
    state = _apply(state, resolve_entities(state, cache, tuning))
    decision = decide_strategy(state, tuning)
    state = _apply(
        state,
        {
            "strategy": decision.strategy,
            "requires_retrieval": decision.requires_retrieval,
            "has_multiple_sub_queries": decision.has_multiple_sub_queries,
        },
    )
    if not state.requires_retrieval:
        suggested = (
            build_ticket_suggestion(state)
            if state.strategy in {QueryStrategy.ACTION_WORKFLOW, QueryStrategy.FALLBACK}
            else None
        )
        state = _apply(state, {"suggested_action": suggested})
        logs = build_mcp_tool_logs(state)
        return {
            "intent": state.intent.value,
            "strategy": state.strategy.value,
            "requires_retrieval": False,
            "resolved_entities": [
                entity.model_dump() for entity in state.resolved_entities
            ],
            "sub_tasks": [],
            "retrieval_errors": {},
            "overall_status": "not_found",
            "sufficiency": 0.0,
            "validated_chunk_count": 0,
            "citations": [],
            "safety_warning": None,
            "suggested_action": suggested,
            "mcp_tool_logs": logs,
            "schema_valid": {
                "citations": valid_ticket_metadata("citationEvent", {"citations": []}),
                "safety_warning": True,
                "suggested_action": suggested is None
                or valid_ticket_metadata("upstreamDraft", suggested),
                "mcp_tool_logs": valid_ticket_metadata(
                    "mcpToolLogsEvent", {"logs": logs}
                ),
            },
        }

    tasks = decompose_query(
        state,
        max_sub_queries=tuning.max_sub_queries,
        catalog_index=cache.get_memory_index(),
    )
    selected_tasks = []
    requests = []
    for task in tasks:
        selection = select_catalog_sources(task, cache, tuning=tuning)
        selected = task.model_copy(
            update={"selected_document_ids": selection.selected_document_ids}
        )
        selected_tasks.append(selected)
        if state.requires_retrieval:
            requests.append(
                RetrievalRequest(
                    sub_query_id=selected.sub_query_id,
                    query=selected.query,
                    document_ids=selected.selected_document_ids,
                    brand=selected.brand,
                    product_model=selected.product_model,
                    error_code=selected.error_code,
                    document_types=selected.document_types,
                    include_general_docs=selected.include_general_docs,
                    top_k=tuning.max_chunks_per_subquery,
                )
            )
    state = _apply(state, {"sub_tasks": selected_tasks})
    outcome = await execute_retrieval_requests(
        requests, embedding_service=embedding_service, tuning=tuning
    )
    items, raw_warning = build_evidence_items(selected_tasks, outcome.results, tuning)
    bundle, sufficiency = validate_evidence_bundle(state, items, raw_warning, tuning)
    state = _apply(state, {"evidence_bundle": bundle})
    suggested = build_ticket_suggestion(state)
    state = _apply(state, {"suggested_action": suggested})
    logs = build_mcp_tool_logs(state, error_subquery_ids=set(outcome.errors))
    return {
        "intent": state.intent.value,
        "strategy": state.strategy.value,
        "requires_retrieval": state.requires_retrieval,
        "resolved_entities": [
            entity.model_dump() for entity in state.resolved_entities
        ],
        "sub_tasks": [task.model_dump() for task in selected_tasks],
        "retrieval_errors": outcome.errors,
        "overall_status": bundle.overall_status.value,
        "sufficiency": sufficiency,
        "validated_chunk_count": len(bundle.items),
        "citations": [
            {
                **{
                    key: citation[key]
                    for key in ("file_name", "page_number", "doc_type")
                },
                "snippet": (citation.get("snippet") or "")[:180],
            }
            for citation in bundle.citations
        ],
        "safety_warning": bundle.safety_warning,
        "suggested_action": suggested,
        "mcp_tool_logs": logs,
        "schema_valid": {
            "citations": valid_ticket_metadata(
                "citationEvent", {"citations": bundle.citations}
            ),
            "safety_warning": bundle.safety_warning is None
            or valid_ticket_metadata(
                "safetyWarningEvent", {"safety_warning": bundle.safety_warning}
            ),
            "suggested_action": suggested is None
            or valid_ticket_metadata("upstreamDraft", suggested),
            "mcp_tool_logs": valid_ticket_metadata("mcpToolLogsEvent", {"logs": logs}),
        },
    }


async def _run(args: argparse.Namespace) -> None:
    settings = get_settings()
    cache = await _prepare_catalog(settings)
    index = cache.get_memory_index()
    snapshot = await cache.get_catalog()
    print(
        f"Catalog: {snapshot.retrieval_ready_count} retrieval-ready documents; "
        f"brands={sorted(index.brands_set)}; models={sorted(index.models_set)}"
    )
    embedding_service = get_embedding_service()
    queries = [args.query] if args.query else None
    if queries is None:
        if not args.interactive:
            raise SystemExit("Provide --query or --interactive")
        queries = []
        while True:
            query = input("query> ").strip()
            if query.casefold() in {"exit", "quit"}:
                break
            if query:
                queries.append(query)
                print(
                    json.dumps(
                        await probe_query(
                            query,
                            settings=settings,
                            cache=cache,
                            embedding_service=embedding_service,
                        ),
                        ensure_ascii=False,
                        indent=2,
                    )
                )
        return
    for query in queries:
        print(
            json.dumps(
                await probe_query(
                    query,
                    settings=settings,
                    cache=cache,
                    embedding_service=embedding_service,
                ),
                ensure_ascii=False,
                indent=2,
            )
        )


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--query")
    group.add_argument("--interactive", action="store_true")
    args = parser.parse_args()
    try:
        await _run(args)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
