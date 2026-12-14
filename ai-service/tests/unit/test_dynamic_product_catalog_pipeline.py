"""TDD tests for dynamic DB/product-catalog-driven entity resolution and routing."""

import asyncio
from datetime import datetime, timezone

import pytest
from app.config import PipelineTuningSettings
from app.schemas.catalog import (
    CatalogOperationalCounts,
    DocumentCatalogEntry,
    DocumentCatalogSnapshot,
)
from app.services.catalog.source_selector import select_catalog_sources
from app.services.document_catalog import DocumentCatalogCache
from app.services.entity_resolution.alias_matcher import is_all_brands_query
from app.services.entity_resolution.entity_resolver import resolve_entities
from app.services.orchestration.decision_engine import decide_strategy
from app.services.orchestration.state import (
    ConfidenceBreakdown,
    IntentType,
    QueryState,
    QueryStrategy,
)
from app.services.orchestration.templates import render_template_response
from app.services.query_engine.conversation_resolver import resolve_conversation_context
from app.services.query_engine.entity_extractor import extract_entities
from app.services.query_engine.input_processor import process_input
from app.services.query_engine.intent_classifier import classify_intent
from app.services.query_engine.query_decomposer import decompose_query


def _build_cache(entries: list[DocumentCatalogEntry]) -> DocumentCatalogCache:
    cache = DocumentCatalogCache()
    asyncio.run(
        cache.accept(
            DocumentCatalogSnapshot(
                version="txid:9100",
                generated_at=datetime.now(timezone.utc),
                total_documents=len(entries),
                retrieval_ready_count=sum(e.retrieval_ready for e in entries),
                operational_counts=CatalogOperationalCounts(
                    pending=0, processing=0, failed=0
                ),
                entries=entries,
            )
        )
    )
    return cache


def _run_pipeline(
    query: str,
    cache: DocumentCatalogCache,
    history: list[dict] | None = None,
):
    tuning = PipelineTuningSettings()
    state = QueryState(
        trace_id="dynamic-catalog-test",
        raw_query=query,
        history=history or [],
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
    conv = resolve_conversation_context(state, history_window=6, catalog_index=index)
    state = state.model_copy(
        update={
            "intent": conv.intent or state.intent,
            "extracted_brands": conv.extracted_brands or state.extracted_brands,
            "extracted_models": conv.extracted_models or state.extracted_models,
            "extracted_error_codes": (
                conv.extracted_error_codes or state.extracted_error_codes
            ),
            "resolved_from_history": conv.resolved_from_history,
            "history_ambiguity_flag": conv.history_ambiguity_flag,
            "requires_clarification": conv.requires_clarification,
            "clarification_reason": conv.clarification_reason,
            "clarification_candidates": conv.clarification_candidates,
        }
    )
    state = state.model_copy(update=resolve_entities(state, cache, tuning))
    decision = decide_strategy(state, tuning)
    state = state.model_copy(update=decision.model_dump())
    return state, decision


@pytest.fixture
def network_and_appliance_cache() -> DocumentCatalogCache:
    entries = [
        DocumentCatalogEntry(
            document_id="doc-asus-ax7800",
            file_name="notice-facile_ASUS_AX7800-Tri-Band-WiFi-Router.pdf",
            normalized_file_name="notice facile asus ax7800 tri band wifi router",
            doc_type="manual",
            manufacturer="ASUS",
            brand="ASUS",
            product_model="RT-AXE7800",
            product_name="ASUS AX7800 Tri Band WiFi Router",
            category="network_device",
            total_chunks=6,
            indexed_chunks=6,
            status="completed",
            retrieval_ready=True,
        ),
        DocumentCatalogEntry(
            document_id="doc-ruijie-ew1800",
            file_name="Ruijie_Reyee_RG-EW1800GX_PRO_Guide.pdf",
            normalized_file_name="ruijie reyee rg ew1800gx pro guide",
            doc_type="manual",
            manufacturer="Ruijie",
            brand="Ruijie",
            product_model="RG-EW1800GX PRO",
            product_name="Bộ phát WiFi 6 Ruijie Reyee EW1800GX PRO",
            category="network_device",
            total_chunks=4,
            indexed_chunks=4,
            status="completed",
            retrieval_ready=True,
        ),
        DocumentCatalogEntry(
            document_id="doc-lg-washer",
            file_name="LG_T2310VBTN_Manual.pdf",
            normalized_file_name="lg t2310vbtn manual",
            doc_type="manual",
            manufacturer="LG",
            brand="LG",
            product_model="T2310VBTN",
            product_name="Máy giặt lồng đứng LG Inverter 10kg màu đen T2310VBTN",
            category="washing_machine",
            total_chunks=10,
            indexed_chunks=10,
            status="completed",
            retrieval_ready=True,
        ),
    ]
    return _build_cache(entries)


def test_asus_ax7800_with_rt_axe7800_resolves_directly_without_clarification(
    network_and_appliance_cache,
):
    state, decision = _run_pipeline(
        "hướng dẫn thiết lập router ASUS AX7800 với mã RT-AXE7800",
        network_and_appliance_cache,
    )
    confirmed_models = [
        e.canonical_value
        for e in state.resolved_entities
        if e.entity_type == "product_model" and e.is_confirmed
    ]
    assert state.intent == IntentType.MANUAL_USAGE
    assert confirmed_models == ["RT-AXE7800"]
    assert state.requires_clarification is False
    assert decision.strategy == QueryStrategy.SINGLE_SOURCE
    assert decision.requires_retrieval is True

    tasks = decompose_query(
        state, catalog_index=network_and_appliance_cache.get_memory_index()
    )
    assert len(tasks) == 1
    assert tasks[0].product_model == "RT-AXE7800"
    outcome = select_catalog_sources(tasks[0], network_and_appliance_cache)
    assert outcome.selected_document_ids == ["doc-asus-ax7800"]


def test_product_name_series_alias_only_resolves_to_canonical_model(
    network_and_appliance_cache,
):
    state, decision = _run_pipeline(
        "hướng dẫn thiết lập router ASUS AX7800",
        network_and_appliance_cache,
    )
    confirmed_models = [
        e.canonical_value
        for e in state.resolved_entities
        if e.entity_type == "product_model" and e.is_confirmed
    ]
    assert confirmed_models == ["RT-AXE7800"]
    assert state.requires_clarification is False
    assert decision.strategy == QueryStrategy.SINGLE_SOURCE


def test_file_name_series_alias_resolves_even_without_product_name():
    cache = _build_cache(
        [
            DocumentCatalogEntry(
                document_id="doc-asus-legacy",
                file_name="notice-facile_ASUS_AX7800-Tri-Band-WiFi-Router.pdf",
                normalized_file_name="notice facile asus ax7800 tri band wifi router",
                doc_type="manual",
                manufacturer="ASUS",
                brand="ASUS",
                product_model="RT-AXE7800",
                category="network_device",
                total_chunks=5,
                indexed_chunks=5,
                status="completed",
                retrieval_ready=True,
            )
        ]
    )
    state, decision = _run_pipeline(
        "hướng dẫn thiết lập router ASUS AX7800 với mã RT-AXE7800",
        cache,
    )
    confirmed_models = [
        e.canonical_value
        for e in state.resolved_entities
        if e.entity_type == "product_model" and e.is_confirmed
    ]
    assert confirmed_models == ["RT-AXE7800"]
    assert state.requires_clarification is False
    assert decision.strategy == QueryStrategy.SINGLE_SOURCE


def test_genuinely_unknown_model_still_fails_closed(network_and_appliance_cache):
    state, decision = _run_pipeline(
        "hướng dẫn thiết lập router ASUS ZZZ9999 với mã RT-AXE7800",
        network_and_appliance_cache,
    )
    assert state.requires_clarification is True
    assert decision.strategy == QueryStrategy.CLARIFICATION


def test_unit_tokens_in_product_name_are_not_indexed_as_model_aliases(
    network_and_appliance_cache,
):
    index = network_and_appliance_cache.get_memory_index()
    assert "10kg" not in index.model_subcodes_map
    assert "ax7800" in index.model_subcodes_map
    assert index.model_subcodes_map["ax7800"] == ("RT-AXE7800",)


def test_unseen_dynamic_brand_and_setup_intent_work_without_hardcoding(
    network_and_appliance_cache,
):
    state, decision = _run_pipeline(
        "thiết lập router Ruijie RG-EW1800GX PRO",
        network_and_appliance_cache,
    )
    assert state.intent == IntentType.MANUAL_USAGE
    assert state.extracted_brands == ["Ruijie"]
    assert decision.strategy == QueryStrategy.SINGLE_SOURCE


def test_all_brands_query_respects_dynamic_catalog_brands(network_and_appliance_cache):
    index = network_and_appliance_cache.get_memory_index()
    assert is_all_brands_query("bảo hành các hãng Ruijie", catalog_index=index) is False
    assert is_all_brands_query("bảo hành tất cả các hãng", catalog_index=index) is True


def test_multiturn_slot_fill_with_dynamic_brand_enriches_manual_query(
    network_and_appliance_cache,
):
    history = [{"role": "user", "content": "hướng dẫn thiết lập router"}]
    state, decision = _run_pipeline(
        "Ruijie RG-EW1800GX PRO",
        network_and_appliance_cache,
        history=history,
    )
    assert state.resolved_from_history is True
    assert state.intent == IntentType.MANUAL_USAGE
    assert decision.strategy == QueryStrategy.SINGLE_SOURCE

    tasks = decompose_query(
        state, catalog_index=network_and_appliance_cache.get_memory_index()
    )
    assert len(tasks) == 1
    assert "thiết lập" in tasks[0].query.casefold()
    assert "RG-EW1800GX PRO" in tasks[0].query


def test_network_device_setup_and_troubleshooting_intents(network_and_appliance_cache):
    setup_state, _ = _run_pipeline(
        "cấu hình wifi cho router ASUS RT-AXE7800",
        network_and_appliance_cache,
    )
    assert setup_state.intent == IntentType.MANUAL_USAGE

    trouble_state, _ = _run_pipeline(
        "router ASUS RT-AXE7800 bị mất mạng đèn đỏ thì làm sao",
        network_and_appliance_cache,
    )
    assert trouble_state.intent == IntentType.TROUBLESHOOTING


def test_templates_do_not_hardcode_home_appliance_only_scope():
    safe = render_template_response(
        QueryState(
            trace_id="t-safe", raw_query="x", strategy=QueryStrategy.SAFE_RESPONSE
        )
    )
    ood = render_template_response(
        QueryState(
            trace_id="t-ood",
            raw_query="x",
            strategy=QueryStrategy.OUT_OF_DOMAIN_RESPONSE,
        )
    )
    assert "thiết bị gia dụng" not in safe.casefold()
    assert "thiết bị gia dụng" not in ood.casefold()
