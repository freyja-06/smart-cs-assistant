"""Catalog-driven extraction scenarios spanning query pipeline layers L1-L5."""

from datetime import datetime, timezone

import pytest
from app.config import PipelineTuningSettings
from app.schemas.catalog import (
    CatalogOperationalCounts,
    DocumentCatalogEntry,
    DocumentCatalogSnapshot,
)
from app.services.document_catalog import DocumentCatalogCache
from app.services.entity_resolution.entity_resolver import resolve_entities
from app.services.orchestration.decision_engine import decide_strategy
from app.services.orchestration.state import ConfidenceBreakdown, QueryState
from app.services.query_engine.conversation_resolver import resolve_conversation_context
from app.services.query_engine.entity_extractor import extract_entities
from app.services.query_engine.input_processor import process_input
from app.services.query_engine.intent_classifier import classify_intent


@pytest.fixture
def catalog_cache() -> DocumentCatalogCache:
    cache = DocumentCatalogCache()
    products = [
        ("Karofi", "KAQ-U95"),
        ("Dyson", "V15 Detect"),
        ("Mitsubishi Electric", "MSY-JW35VF"),
        ("Sharp", "R-205VN"),
    ]
    entries = [
        DocumentCatalogEntry(
            document_id=f"catalog-{index}",
            file_name=f"{brand}_{model}.pdf",
            normalized_file_name=f"{brand} {model}".casefold(),
            doc_type="manual",
            manufacturer=brand,
            brand=brand,
            product_model=model,
            category="appliance",
            total_chunks=2,
            indexed_chunks=2,
            status="completed",
            retrieval_ready=True,
        )
        for index, (brand, model) in enumerate(products)
    ]

    import asyncio

    asyncio.run(
        cache.accept(
            DocumentCatalogSnapshot(
                version="txid:9001",
                generated_at=datetime.now(timezone.utc),
                total_documents=len(entries),
                retrieval_ready_count=len(entries),
                operational_counts=CatalogOperationalCounts(
                    pending=0, processing=0, failed=0
                ),
                entries=entries,
            )
        )
    )
    return cache


def _run(query: str, cache: DocumentCatalogCache, history: list[dict] | None = None):
    tuning = PipelineTuningSettings()
    state = QueryState(
        trace_id="catalog-driven", raw_query=query, history=history or []
    )
    state = state.model_copy(
        update=process_input(state, max_chars=tuning.max_query_chars)
    )
    index = cache.get_memory_index()
    entities = extract_entities(
        state.raw_query, state.normalized_query, catalog_index=index
    )
    classification = classify_intent(state.normalized_query, entities)
    state = state.model_copy(
        update={
            "intent": classification.intent,
            "secondary_intents": classification.secondary_intents,
            "extracted_brands": entities.brands,
            "extracted_models": entities.models,
            "extracted_error_codes": entities.error_codes,
            "extracted_doc_types": entities.doc_types,
            "confidence": ConfidenceBreakdown(
                intent_confidence=classification.confidence
            ),
        }
    )
    state = state.model_copy(
        update=resolve_conversation_context(
            state, history_window=6, catalog_index=index
        ).model_dump(exclude_unset=True)
    )
    state = state.model_copy(update=resolve_entities(state, cache, tuning))
    return state, decide_strategy(state, tuning)


def test_unseen_karofi_warranty_is_catalog_resolved(catalog_cache):
    state, decision = _run(
        "Chính sách bảo hành máy lọc nước Karofi KAQ-U95 là gì?", catalog_cache
    )
    assert state.extracted_brands == ["Karofi"]
    assert state.extracted_models == ["KAQ-U95"]
    assert state.resolved_entities
    assert decision.strategy.value == "single_source"


def test_dyson_and_mitsubishi_comparison_keeps_both_catalog_entities(catalog_cache):
    state, _ = _run(
        "So sánh Dyson V15 Detect với Mitsubishi Electric MSY-JW35VF", catalog_cache
    )
    assert set(state.extracted_brands) == {"Dyson", "Mitsubishi Electric"}
    assert set(state.extracted_models) == {"V15 Detect", "MSY-JW35VF"}
    assert len(state.resolved_entities) >= 2


def test_sharp_microwave_model_and_error_code_are_extracted(catalog_cache):
    state, _ = _run(
        "Lò vi sóng Sharp R-205VN báo lỗi E1, xử lý thế nào?", catalog_cache
    )
    assert state.extracted_brands == ["Sharp"]
    assert state.extracted_models == ["R-205VN"]
    assert state.extracted_error_codes == ["E1"]
    assert state.resolved_entities


def test_multiturn_dyson_reference_inherits_catalog_model(catalog_cache):
    state, _ = _run(
        "Còn bảo hành thì sao?",
        catalog_cache,
        history=[
            {"role": "user", "content": "Tôi cần hướng dẫn dùng Dyson V15 Detect"}
        ],
    )
    assert state.resolved_from_history is True
    assert state.extracted_brands == ["Dyson"]
    assert state.extracted_models == ["V15 Detect"]
    assert state.resolved_entities
