"""Test-first regressions for the six Phase 3 strategy root-cause groups."""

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
from app.services.orchestration.state import IntentType, QueryState, QuerySubTask
from app.services.query_engine.conversation_resolver import (
    resolve_conversation_context,
)
from app.services.query_engine.entity_extractor import extract_entities
from app.services.query_engine.intent_classifier import classify_intent
from app.services.query_engine.query_decomposer import decompose_query
from app.services.query_engine.query_normalizer import normalize_query_text


def _classify(query: str):
    normalized = normalize_query_text(query)
    return classify_intent(normalized, extract_entities(query, normalized))


def _state(query: str, history: list[dict], intent: IntentType) -> QueryState:
    normalized = normalize_query_text(query)
    entities = extract_entities(query, normalized)
    return QueryState(
        trace_id="phase3-root-cause",
        raw_query=query,
        normalized_query=normalized,
        history=history,
        intent=intent,
        extracted_brands=entities.brands,
        extracted_models=entities.models,
        extracted_error_codes=entities.error_codes,
    )


def test_inherits_unmarked_followup_context_but_not_new_topic():
    history = [{"role": "user", "content": "Tôi dùng máy giặt LG F2515SNTG."}]
    update = resolve_conversation_context(
        _state("Áp lực nước tối thiểu là bao nhiêu?", history, IntentType.MANUAL_USAGE)
    )
    assert update.resolved_from_history is True
    assert update.extracted_models == ["F2515SNTG"]

    switched = resolve_conversation_context(
        _state("Điều hòa Panasonic bảo hành bao lâu?", history, IntentType.WARRANTY)
    )
    assert switched.resolved_from_history is False
    assert switched.extracted_models == []
    assert switched.extracted_brands == ["Panasonic"]


@pytest.mark.parametrize(
    "query, expected",
    [
        (
            "Máy giặt LG T2516DX5G không kết nối Wi-Fi, phải đổi gì?",
            IntentType.TROUBLESHOOTING,
        ),
        (
            "Nồi chiên không dầu có được đổ dầu ăn vào đáy nồi không?",
            IntentType.MANUAL_USAGE,
        ),
        ("Máy giặt LG áp lực nước tối thiểu bao nhiêu?", IntentType.MANUAL_USAGE),
        ("Điều hòa Panasonic khóa bảng điều khiển thế nào?", IntentType.MANUAL_USAGE),
    ],
)
def test_catalog_product_operation_signals_do_not_fall_to_unknown(query, expected):
    assert _classify(query).intent is expected


def test_warranty_issue_language_does_not_add_generic_error_or_troubleshooting():
    result = _classify("Lỗi linh kiện có được bảo hành hoặc đổi mới không?")
    assert result.intent is IntentType.WARRANTY
    assert IntentType.ERROR_CODE_LOOKUP not in result.secondary_intents
    assert IntentType.TROUBLESHOOTING not in result.secondary_intents


def test_warranty_policy_phrasing_wins_over_generic_issue_terms():
    result = _classify(
        "Chính sách chung về khuyết tật và loại trừ trách nhiệm bảo hành thế nào?"
    )
    assert result.intent is IntentType.WARRANTY


def test_quat_dung_does_not_match_quat_dung_as_a_troubleshooting_phrase():
    result = _classify("Quạt dừng thì chính sách đổi trả có áp dụng không?")
    assert result.intent is IntentType.WARRANTY


def test_warranty_query_with_non_catalog_part_does_not_create_unknown_model_clarification():
    query = (
        "Thợ tự thay dây điện không phải linh kiện chính hãng cho máy hút bụi, "
        "giờ máy hỏng thì có được bảo hành không?"
    )
    normalized = normalize_query_text(query)
    entities = extract_entities(query, normalized)
    result = classify_intent(normalized, entities)
    state = QueryState(
        trace_id="warranty-part",
        raw_query=query,
        normalized_query=normalized,
        intent=result.intent,
        extracted_brands=entities.brands,
        extracted_models=entities.models,
        extracted_error_codes=entities.error_codes,
    )
    update = resolve_conversation_context(state)
    assert entities.models == []
    assert update.clarification_reason is None


def test_extractor_rejects_administrative_error_codes_and_network_models():
    entities = extract_entities(
        "Lỗi NSX, bảo hành 11/2025, Wi-Fi 5GHz WPA2 SSID và 2.4GHz",
        normalize_query_text(
            "Lỗi NSX, bảo hành 11/2025, Wi-Fi 5GHz WPA2 SSID và 2.4GHz"
        ),
    )
    assert entities.error_codes == []
    assert entities.models == []


def test_safety_doc_type_keeps_manual_candidates():
    state = QueryState(
        trace_id="decompose-safety",
        raw_query="Cảnh báo an toàn khi sử dụng nồi chiên",
        normalized_query="Cảnh báo an toàn khi sử dụng nồi chiên",
        intent=IntentType.MANUAL_USAGE,
        extracted_doc_types=["safety"],
    )
    tasks = decompose_query(state, max_sub_queries=4)
    assert tasks
    assert {"manual", "guide", "safety", "faq"}.issubset(set(tasks[0].document_types))


def _entry(document_id: str, category: str, file_name: str) -> DocumentCatalogEntry:
    return DocumentCatalogEntry(
        document_id=document_id,
        file_name=file_name,
        normalized_file_name=file_name.casefold(),
        doc_type="manual",
        brand="TestBrand",
        manufacturer="TestBrand",
        product_model=None,
        category=category,
        total_chunks=1,
        indexed_chunks=1,
        status="completed",
        retrieval_ready=True,
    )


@pytest.mark.anyio
async def test_c3_source_selection_filters_by_product_category():
    cache = DocumentCatalogCache()
    entries = [
        _entry("fryer", "fryer", "Manual_fryer.pdf"),
        _entry("washer", "washing_machine", "Manual_washer.pdf"),
    ]
    await cache.accept(
        DocumentCatalogSnapshot(
            version="txid:600",
            generated_at=datetime.now(timezone.utc),
            total_documents=2,
            retrieval_ready_count=2,
            operational_counts=CatalogOperationalCounts(
                pending=0, processing=0, failed=0
            ),
            entries=entries,
        )
    )
    result = select_catalog_sources(
        QuerySubTask(
            sub_query_id="q1",
            query="Nồi chiên có được đổ dầu vào đáy nồi không?",
            intent=IntentType.MANUAL_USAGE,
        ),
        cache,
        tuning=PipelineTuningSettings(max_selected_sources=10),
    )
    assert result.selected_document_ids == ["fryer"]


def test_commercial_and_programming_queries_are_out_of_domain_but_product_life_context_is_not():
    assert (
        _classify("Giá bán nồi chiên Philips HD9252/90 hôm nay?").intent
        is IntentType.OUT_OF_DOMAIN
    )
    assert _classify("Viết code Python sắp xếp mảng").intent is IntentType.OUT_OF_DOMAIN
    assert (
        _classify("Đi du lịch 2 tuần không dùng máy giặt LG F2515SNTG").intent
        is not IntentType.OUT_OF_DOMAIN
    )
    assert (
        _classify("Giá đỡ ống xả máy giặt LG dùng thế nào?").intent
        is not IntentType.OUT_OF_DOMAIN
    )
