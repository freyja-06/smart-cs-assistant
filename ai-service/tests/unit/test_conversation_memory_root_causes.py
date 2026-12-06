"""TDD regression suite for conversation-memory root causes (Clusters A, B, C)."""

import asyncio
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
from app.services.evidence.citation_builder import build_ticket_suggestion
from app.services.orchestration.decision_engine import decide_strategy
from app.services.orchestration.state import (
    EntityResolutionItem,
    IntentType,
    QueryState,
    QueryStrategy,
)
from app.services.query_engine.conversation_resolver import (
    resolve_conversation_context,
)
from app.services.query_engine.entity_extractor import extract_entities
from app.services.query_engine.intent_classifier import classify_intent
from app.services.query_engine.query_decomposer import decompose_query
from app.services.query_engine.query_normalizer import normalize_query_text


def _build_catalog() -> DocumentCatalogCache:
    entries = [
        DocumentCatalogEntry(
            document_id="doc-lg-wm",
            file_name="Manual_1_May_giat_long_dung_LG_Inverter_10kg_T2310VBTN.pdf",
            normalized_file_name="manual 1 may giat long dung lg t2310vbtn",
            doc_type="manual",
            status="completed",
            retrieval_ready=True,
            brand="LG",
            manufacturer="LG",
            product_model="T2310VBTN",
            category="washing_machine",
            section_titles=["Xử lý sự cố"],
            total_chunks=1,
            indexed_chunks=1,
        ),
        DocumentCatalogEntry(
            document_id="doc-lg-f2515",
            file_name="Manual_2_LG_F2515SNTG.pdf",
            normalized_file_name="manual 2 lg f2515sntg",
            doc_type="manual",
            status="completed",
            retrieval_ready=True,
            brand="LG",
            manufacturer="LG",
            product_model="F2515SNTG",
            category="washing_machine",
            section_titles=["Hướng dẫn sử dụng"],
            total_chunks=1,
            indexed_chunks=1,
        ),
        DocumentCatalogEntry(
            document_id="doc-pana-u12",
            file_name="Manual_5_Panasonic_Dieu_hoa_Mot_chieu_Inverter_U.pdf",
            normalized_file_name="manual 5 panasonic dieu hoa inverter u",
            doc_type="manual",
            status="completed",
            retrieval_ready=True,
            brand="Panasonic",
            manufacturer="Panasonic",
            product_model="CU/CS-U12BKH-8",
            category="air_conditioner",
            section_titles=["Troubleshooting"],
            total_chunks=1,
            indexed_chunks=1,
        ),
        DocumentCatalogEntry(
            document_id="doc-pana-xu9",
            file_name="Manual_4_Panasonic_Dieu_hoa_Mot_chieu_Inverter_AERO_XU.pdf",
            normalized_file_name="manual 4 panasonic dieu hoa aero xu",
            doc_type="manual",
            status="completed",
            retrieval_ready=True,
            brand="Panasonic",
            manufacturer="Panasonic",
            product_model="CU/CS-XU9BKH-8",
            category="air_conditioner",
            section_titles=["Troubleshooting"],
            total_chunks=1,
            indexed_chunks=1,
        ),
        DocumentCatalogEntry(
            document_id="doc-pana-warranty",
            file_name="Panasonic.docx",
            normalized_file_name="panasonic warranty",
            doc_type="warranty_policy",
            status="completed",
            retrieval_ready=True,
            brand="Panasonic",
            manufacturer="Panasonic",
            product_model=None,
            category=None,
            section_titles=["Thời hạn bảo hành sản phẩm"],
            total_chunks=1,
            indexed_chunks=1,
        ),
        DocumentCatalogEntry(
            document_id="doc-philips-9252",
            file_name="Manual_7_Philips_HD9252_90.pdf",
            normalized_file_name="manual 7 philips hd9252 90",
            doc_type="manual",
            status="completed",
            retrieval_ready=True,
            brand="Philips",
            manufacturer="Philips",
            product_model="HD9252/90",
            category="air_fryer",
            section_titles=["Hướng dẫn sử dụng"],
            total_chunks=1,
            indexed_chunks=1,
        ),
    ]
    cache = DocumentCatalogCache()
    asyncio.run(
        cache.accept(
            DocumentCatalogSnapshot(
                version="txid:50",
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


def _run_pipeline_analysis(
    query: str, history: list[dict], cache: DocumentCatalogCache
):
    index = cache.get_memory_index()
    norm = normalize_query_text(query)
    ent = extract_entities(query, norm, catalog_index=index)
    cls = classify_intent(norm, ent)
    state = QueryState(
        trace_id="t-cm50",
        raw_query=query,
        normalized_query=norm,
        history=history,
        intent=cls.intent,
        secondary_intents=cls.secondary_intents,
        extracted_brands=ent.brands,
        extracted_models=ent.models,
        extracted_error_codes=ent.error_codes,
        extracted_doc_types=ent.doc_types,
    )
    conv = resolve_conversation_context(state, catalog_index=index)
    state = state.model_copy(
        update={
            "intent": conv.intent or cls.intent,
            "extracted_brands": conv.extracted_brands or ent.brands,
            "extracted_models": conv.extracted_models or ent.models,
            "extracted_error_codes": conv.extracted_error_codes or ent.error_codes,
            "resolved_from_history": conv.resolved_from_history,
            "history_ambiguity_flag": conv.history_ambiguity_flag,
            "requires_clarification": conv.requires_clarification,
            "clarification_reason": conv.clarification_reason,
            "clarification_candidates": conv.clarification_candidates,
        }
    )
    tuning = PipelineTuningSettings()
    resolved = resolve_entities(state, cache, tuning)
    state = state.model_copy(update=resolved)
    decision = decide_strategy(state, tuning)
    state = state.model_copy(update=decision.model_dump())
    return state, decision


# ── Cluster A: Slot-filling brand/model replies (CM-10, CM-11, CM-12, CM-14) ──


def test_slot_filling_brand_and_model_inherits_error_code_and_intent_cm10():
    cache = _build_catalog()
    history = [
        {"role": "user", "content": "Máy nhà mình báo lỗi OE là sao?"},
        {
            "role": "assistant",
            "content": "Bạn vui lòng cho biết hãng hoặc mã model máy.",
        },
    ]
    state, decision = _run_pipeline_analysis("LG T2310VBTN", history, cache)

    assert state.resolved_from_history is True
    assert state.intent is IntentType.ERROR_CODE_LOOKUP
    assert state.extracted_brands == ["LG"]
    assert state.extracted_models == ["T2310VBTN"]
    assert [c.upper() for c in state.extracted_error_codes] == ["OE"]
    assert decision.strategy is QueryStrategy.SINGLE_SOURCE

    tasks = decompose_query(state, catalog_index=cache.get_memory_index())
    assert len(tasks) == 1
    assert tasks[0].intent is IntentType.ERROR_CODE_LOOKUP
    assert tasks[0].error_code == "OE"
    assert "oe" in tasks[0].query.casefold()


def test_slot_filling_brand_only_inherits_warranty_and_enriches_query_cm11():
    cache = _build_catalog()
    history = [
        {"role": "user", "content": "Chính sách bảo hành bao lâu vậy?"},
        {
            "role": "assistant",
            "content": "Mình cần thêm thông tin hãng hoặc model.",
        },
    ]
    state, decision = _run_pipeline_analysis("Panasonic", history, cache)

    assert state.resolved_from_history is True
    assert state.intent is IntentType.WARRANTY
    assert state.extracted_brands == ["Panasonic"]
    assert state.extracted_models == []
    assert decision.strategy is QueryStrategy.SINGLE_SOURCE

    tasks = decompose_query(state, catalog_index=cache.get_memory_index())
    assert len(tasks) == 1
    assert tasks[0].intent is IntentType.WARRANTY
    assert tasks[0].document_types == ["warranty_policy"]
    assert "bảo hành" in tasks[0].query.casefold()


def test_warranty_decomposer_appends_policy_phrase_when_bare_brand_and_no_history():
    state = QueryState(
        trace_id="t-war-bare",
        raw_query="Panasonic",
        normalized_query="Panasonic",
        intent=IntentType.WARRANTY,
        strategy=QueryStrategy.SINGLE_SOURCE,
        resolved_from_history=True,
        resolved_entities=[
            EntityResolutionItem(
                entity_type="brand",
                original_value="Panasonic",
                canonical_value="Panasonic",
                match_type="exact",
                confidence=1.0,
                is_confirmed=True,
            )
        ],
    )
    tasks = decompose_query(state)
    assert len(tasks) == 1
    assert "bảo hành" in tasks[0].query.casefold()


def test_slot_filling_subcode_model_inherits_h11_cm12():
    cache = _build_catalog()
    history = [
        {"role": "user", "content": "Điều hòa nhà tôi nhấp nháy lỗi H11"},
        {
            "role": "assistant",
            "content": "Bạn cho mình biết mã model điều hòa nhé.",
        },
    ]
    state, decision = _run_pipeline_analysis("CS-U12BKH-8", history, cache)

    assert state.resolved_from_history is True
    assert state.intent is IntentType.ERROR_CODE_LOOKUP
    assert [c.upper() for c in state.extracted_error_codes] == ["H11"]
    assert decision.strategy is QueryStrategy.SINGLE_SOURCE

    tasks = decompose_query(state, catalog_index=cache.get_memory_index())
    assert tasks[0].product_model == "CU/CS-U12BKH-8"
    assert tasks[0].error_code == "H11"
    assert "h11" in tasks[0].query.casefold()


def test_slot_filling_brand_alias_pana_inherits_h19_cm14():
    cache = _build_catalog()
    history = [
        {"role": "user", "content": "Máy báo lỗi H19 là lỗi gì?"},
        {"role": "assistant", "content": "Bạn vui lòng cung cấp thêm hãng và model."},
    ]
    state, decision = _run_pipeline_analysis("pana", history, cache)

    assert state.resolved_from_history is True
    assert state.intent is IntentType.ERROR_CODE_LOOKUP
    confirmed_brands = [
        e.canonical_value
        for e in state.resolved_entities
        if e.entity_type == "brand" and e.is_confirmed
    ]
    assert confirmed_brands == ["Panasonic"]
    assert [c.upper() for c in state.extracted_error_codes] == ["H19"]
    assert decision.strategy is QueryStrategy.SINGLE_SOURCE


def test_context_switch_with_new_brand_or_model_never_inherits_old_scope():
    cache = _build_catalog()
    history = [
        {"role": "user", "content": "Máy giặt LG T2310VBTN báo lỗi IE là gì?"},
        {"role": "assistant", "content": "Lỗi IE là lỗi cấp nước."},
    ]

    # CM-22: switch to Panasonic warranty
    s22, d22 = _run_pipeline_analysis(
        "Còn điều hòa Panasonic thì bảo hành bao lâu?", history, cache
    )
    assert s22.resolved_from_history is False
    assert s22.extracted_models == []
    assert s22.extracted_error_codes == []
    assert d22.strategy is QueryStrategy.SINGLE_SOURCE

    # CM-23: switch to another LG model
    s23, _ = _run_pipeline_analysis(
        "Thế trên F2515SNTG thì bật khóa trẻ em thế nào?", history, cache
    )
    assert s23.resolved_from_history is False
    assert s23.extracted_models == ["F2515SNTG"]

    # CM-25: switch to unindexed Daikin
    s25, d25 = _run_pipeline_analysis(
        "Còn điều hòa Daikin báo lỗi U4 là gì?", history, cache
    )
    assert s25.resolved_from_history is False
    assert s25.extracted_models == []
    assert d25.strategy is QueryStrategy.FALLBACK


# ── Cluster B: Narrow "chuyển sang" escalation regex (CM-24) ──


@pytest.mark.parametrize(
    "query, expected_intent",
    [
        (
            "Giờ nó lại chuyển sang báo lỗi OE thì sao?",
            IntentType.ERROR_CODE_LOOKUP,
        ),
        (
            "Máy chuyển sang chế độ giữ ấm như thế nào?",
            IntentType.MANUAL_USAGE,
        ),
        (
            "Chuyển sang nồi chiên Philips HD9252/90 nhé",
            IntentType.MANUAL_USAGE,
        ),
    ],
)
def test_chuyen_sang_non_escalation_is_not_action_request(query, expected_intent):
    norm = normalize_query_text(query)
    ent = extract_entities(query, norm)
    result = classify_intent(norm, ent)
    assert result.intent is not IntentType.ACTION_REQUEST
    assert result.intent is expected_intent


def test_cm24_error_code_switch_keeps_model_and_routes_single_source():
    cache = _build_catalog()
    history = [
        {"role": "user", "content": "Máy giặt LG T2310VBTN báo lỗi IE"},
        {"role": "assistant", "content": "Lỗi IE là lỗi cấp nước."},
    ]
    state, decision = _run_pipeline_analysis(
        "Giờ nó lại chuyển sang báo lỗi OE thì sao?", history, cache
    )

    assert state.intent is IntentType.ERROR_CODE_LOOKUP
    assert state.resolved_from_history is True
    assert state.extracted_models == ["T2310VBTN"]
    assert [c.upper() for c in state.extracted_error_codes] == ["OE"]
    assert decision.strategy is QueryStrategy.SINGLE_SOURCE


@pytest.mark.parametrize(
    "query",
    [
        "Vui lòng chuyển sang nhân viên hỗ trợ giúp mình",
        "Chuyển sang bộ phận bảo hành giúp tôi",
        "Chuyển cho kỹ thuật viên kiểm tra",
        "Chuyển sang tổng đài viên",
        "Chuyển sang ticket giúp mình",
    ],
)
def test_chuyen_sang_escalation_targets_remain_action_request(query):
    norm = normalize_query_text(query)
    ent = extract_entities(query, norm)
    result = classify_intent(norm, ent)
    assert result.intent is IntentType.ACTION_REQUEST


# ── Cluster C: ACTION_REQUEST inherits context (CM-48) while protecting CM-49 ──


def test_action_request_inherits_model_and_error_for_ticket_draft_cm48():
    cache = _build_catalog()
    history = [
        {"role": "user", "content": "Máy giặt LG T2310VBTN báo lỗi IE"},
        {
            "role": "assistant",
            "content": "Bạn kiểm tra van nước và vệ sinh lưới lọc đầu vào.",
        },
    ]
    state, decision = _run_pipeline_analysis(
        "Mình vệ sinh lưới lọc rồi nhưng máy vẫn không cấp nước, "
        "tạo phiếu hỗ trợ giúp mình",
        history,
        cache,
    )

    assert state.intent is IntentType.ACTION_REQUEST
    assert state.resolved_from_history is True
    assert decision.strategy is QueryStrategy.ACTION_WORKFLOW

    draft = build_ticket_suggestion(state)
    assert draft is not None
    assert draft["action"] == "create_ticket"
    assert draft["payload"]["product_model"] == "T2310VBTN"
    assert draft["payload"]["error_code"] == "IE"


def test_action_request_without_issue_still_clarifies_cm49():
    cache = _build_catalog()
    history = [
        {"role": "user", "content": "Điều hòa CU/CS-XU9BKH-8 có mấy chế độ gió?"},
        {
            "role": "assistant",
            "content": "Có các mức tốc độ quạt tự động và thủ công.",
        },
    ]
    state, decision = _run_pipeline_analysis("Tạo ticket giúp mình", history, cache)

    assert state.intent is IntentType.ACTION_REQUEST
    assert decision.strategy is QueryStrategy.CLARIFICATION
    assert decision.reason == "action_request_missing_details"
