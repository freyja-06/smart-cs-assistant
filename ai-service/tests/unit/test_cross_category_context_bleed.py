"""TDD suite for cross-category context bleed prevention and fallback messaging."""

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
from app.services.entity_resolution.entity_resolver import resolve_entities
from app.services.orchestration.decision_engine import decide_strategy
from app.services.orchestration.state import (
    EntityResolutionItem,
    IntentType,
    QueryState,
    QueryStrategy,
    QuerySubTask,
)
from app.services.orchestration.templates import render_template_response
from app.services.query_engine.conversation_resolver import (
    resolve_conversation_context,
)
from app.services.query_engine.entity_extractor import extract_entities
from app.services.query_engine.intent_classifier import classify_intent
from app.services.query_engine.query_decomposer import decompose_query
from app.services.query_engine.query_normalizer import (
    detect_query_category,
    normalize_query_text,
)


def _build_multi_category_catalog() -> DocumentCatalogCache:
    entries = [
        DocumentCatalogEntry(
            document_id="doc-lg-wm-1",
            file_name="Manual_1_May_giat_LG_T2310VBTN.pdf",
            normalized_file_name="manual 1 may giat lg t2310vbtn",
            doc_type="manual",
            status="completed",
            retrieval_ready=True,
            brand="LG",
            manufacturer="LG",
            product_model="T2310VBTN",
            category="washing_machine",
            section_titles=["Bảng mã lỗi"],
            total_chunks=1,
            indexed_chunks=1,
        ),
        DocumentCatalogEntry(
            document_id="doc-lg-warranty",
            file_name="LG.docx",
            normalized_file_name="lg warranty",
            doc_type="warranty_policy",
            status="completed",
            retrieval_ready=True,
            brand="LG",
            manufacturer="LG",
            product_model=None,
            category=None,
            section_titles=["Chính sách bảo hành LG"],
            total_chunks=1,
            indexed_chunks=1,
        ),
        DocumentCatalogEntry(
            document_id="doc-pana-ac-u12",
            file_name="Manual_5_Panasonic_Dieu_hoa_U.pdf",
            normalized_file_name="manual 5 panasonic dieu hoa u",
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
            document_id="doc-philips-fryer",
            file_name="Manual_7_Philips_HD9252_90.pdf",
            normalized_file_name="manual 7 philips hd9252 90",
            doc_type="manual",
            status="completed",
            retrieval_ready=True,
            brand="Philips",
            manufacturer="Philips",
            product_model="HD9252/90",
            category="fryer",
            section_titles=["Xử lý sự cố"],
            total_chunks=1,
            indexed_chunks=1,
        ),
        DocumentCatalogEntry(
            document_id="doc-tplink-router",
            file_name="Manual_TPLink_Router_AX55.pdf",
            normalized_file_name="manual tplink router ax55",
            doc_type="manual",
            status="completed",
            retrieval_ready=True,
            brand="TP-Link",
            manufacturer="TP-Link",
            product_model="Archer AX55",
            category="network_device",
            section_titles=["Troubleshooting"],
            total_chunks=1,
            indexed_chunks=1,
        ),
    ]
    cache = DocumentCatalogCache()
    asyncio.run(
        cache.accept(
            DocumentCatalogSnapshot(
                version="txid:777",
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


def _analyze_and_select(query: str, history: list[dict], cache: DocumentCatalogCache):
    index = cache.get_memory_index()
    norm = normalize_query_text(query)
    ent = extract_entities(query, norm, catalog_index=index)
    cls = classify_intent(norm, ent)
    state = QueryState(
        trace_id="t-bleed",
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
    tasks = decompose_query(state, catalog_index=index)
    outcome = select_catalog_sources(tasks[0], cache, tuning=tuning)
    return state, decision, tasks[0], outcome


@pytest.mark.parametrize(
    "query, expected_category",
    [
        ("Máy giặt lg thinq của tôi đang báo lỗi E10", "washing_machine"),
        ("máy giăqtj của tôi gặp lỗi h32", "washing_machine"),
        ("điều hòa của tôi báo lỗi h12", "air_conditioner"),
        ("nồi chiên không dầu bị khói trắng", "fryer"),
        ("router không vào được mạng", "network_device"),
        ("tủ lạnh bị đóng tuyết", "refrigerator"),
        ("tivi không lên hình", "television"),
        ("lò vi sóng không nóng", "microwave"),
        ("bếp từ báo lỗi E0", "induction_cooker"),
        ("máy rửa bát không xả nước", "dishwasher"),
        ("máy lọc nước chạy liên tục", "water_purifier"),
        ("robot hút bụi không sạc được", "vacuum"),
        ("máy lọc không khí báo đèn đỏ", "air_purifier"),
        ("Có rửa giỏ bằng máy rửa bát được không?", None),
        ("Bộ lọc xơ vải thì mấy lần giặt nên vệ sinh một lần?", None),
    ],
)
def test_detect_query_category_covers_catalog_and_general_appliances(
    query: str, expected_category: str | None
):
    assert detect_query_category(query) == expected_category


def test_real_turn1_to_turn3_washer_lg_to_aircon_h12_blocks_lg_bleed():
    cache = _build_multi_category_catalog()
    history = [
        {"role": "user", "content": "Máy giặt lg thinq của tôi đang báo lỗi E10"},
        {
            "role": "assistant",
            "content": "Trong tài liệu LG hiện có chưa ghi nhận mã lỗi E10.",
        },
    ]
    state, decision, task, outcome = _analyze_and_select(
        "điều hòa của tôi báo lỗi h12", history, cache
    )

    assert state.resolved_from_history is False
    assert state.extracted_brands == []
    assert state.extracted_models == []
    assert [c.upper() for c in state.extracted_error_codes] == ["H12"]
    assert decision.strategy is QueryStrategy.SINGLE_SOURCE
    assert task.brand is None
    assert outcome.selected_document_ids == ["doc-pana-ac-u12"]


def test_switching_between_catalog_categories_blocks_old_brand_and_model():
    cache = _build_multi_category_catalog()

    # air_conditioner (Panasonic) -> fryer
    ac_history = [
        {"role": "user", "content": "Điều hòa Panasonic CU/CS-U12BKH-8 báo lỗi H11"},
        {"role": "assistant", "content": "H11 là lỗi giao tiếp dàn lạnh/dàn nóng."},
    ]
    s_fryer, _, t_fryer, out_fryer = _analyze_and_select(
        "nồi chiên báo lỗi E1 là gì vậy?", ac_history, cache
    )
    assert s_fryer.resolved_from_history is False
    assert s_fryer.extracted_brands == []
    assert s_fryer.extracted_models == []
    assert t_fryer.brand is None
    assert out_fryer.selected_document_ids == ["doc-philips-fryer"]

    # fryer (Philips) -> network_device
    fryer_history = [
        {"role": "user", "content": "Mình dùng nồi chiên Philips HD9252/90"},
        {"role": "assistant", "content": "Bạn cần hỗ trợ gì về HD9252/90?"},
    ]
    s_net, _, t_net, out_net = _analyze_and_select(
        "router báo lỗi E2 là sao?", fryer_history, cache
    )
    assert s_net.resolved_from_history is False
    assert s_net.extracted_brands == []
    assert s_net.extracted_models == []
    assert t_net.brand is None
    assert out_net.selected_document_ids == ["doc-tplink-router"]


def test_switching_to_out_of_catalog_appliance_blocks_bleed_and_returns_empty_sources():
    cache = _build_multi_category_catalog()
    history = [
        {"role": "user", "content": "Máy giặt LG T2310VBTN báo lỗi IE"},
        {"role": "assistant", "content": "Lỗi IE là lỗi cấp nước."},
    ]
    # Use error code query on refrigerator so it enters retrieval without clarification
    state, _, task, outcome = _analyze_and_select(
        "tủ lạnh báo lỗi F1 bị đóng tuyết", history, cache
    )
    assert state.resolved_from_history is False
    assert state.extracted_brands == []
    assert state.extracted_models == []
    assert task.brand is None
    assert outcome.selected_document_ids == []
    assert outcome.warnings == ["no_documents_for_category:refrigerator"]

    # Pure symptom "tủ lạnh bị đóng tuyết" also blocks LG inheritance cleanly
    norm = normalize_query_text("tủ lạnh bị đóng tuyết")
    ent = extract_entities(
        "tủ lạnh bị đóng tuyết", norm, catalog_index=cache.get_memory_index()
    )
    cls = classify_intent(norm, ent)
    st_sym = QueryState(
        trace_id="t-fridge",
        raw_query="tủ lạnh bị đóng tuyết",
        normalized_query=norm,
        history=history,
        intent=cls.intent,
    )
    conv_sym = resolve_conversation_context(
        st_sym, catalog_index=cache.get_memory_index()
    )
    assert conv_sym.resolved_from_history is False
    assert conv_sym.extracted_brands == []
    assert conv_sym.extracted_models == []

    direct_out = select_catalog_sources(
        QuerySubTask(
            sub_query_id="Q1",
            query="tủ lạnh bị đóng tuyết",
            intent=IntentType.TROUBLESHOOTING,
        ),
        cache,
    )
    assert direct_out.selected_document_ids == []
    assert direct_out.warnings == ["no_documents_for_category:refrigerator"]


def test_same_category_followup_still_inherits_brand():
    cache = _build_multi_category_catalog()
    history = [
        {"role": "user", "content": "Máy giặt LG báo lỗi IE"},
        {"role": "assistant", "content": "Lỗi IE là lỗi cấp nước."},
    ]
    state, decision, task, outcome = _analyze_and_select(
        "máy giặt này bảo hành mấy năm?", history, cache
    )
    assert state.resolved_from_history is True
    assert state.extracted_brands == ["LG"]
    assert decision.strategy is QueryStrategy.SINGLE_SOURCE
    assert task.brand == "LG"
    assert outcome.selected_document_ids == ["doc-lg-warranty"]


def test_source_selector_blocks_brand_category_mismatch_on_technical_intents():
    cache = _build_multi_category_catalog()
    out = select_catalog_sources(
        QuerySubTask(
            sub_query_id="Q1",
            query="điều hòa báo lỗi H12",
            intent=IntentType.ERROR_CODE_LOOKUP,
            brand="LG",
            error_code="H12",
        ),
        cache,
    )
    assert out.selected_document_ids == []
    assert out.warnings == ["brand_category_mismatch:LG:air_conditioner"]

    # Warranty intent with brand="LG" still selects general LG warranty doc
    out_warranty = select_catalog_sources(
        QuerySubTask(
            sub_query_id="Q1",
            query="điều hòa LG bảo hành bao lâu?",
            intent=IntentType.WARRANTY,
            brand="LG",
        ),
        cache,
    )
    assert out_warranty.selected_document_ids == ["doc-lg-warranty"]


def test_fallback_templates_explain_category_mismatch_and_unlisted_error_code():
    # 1. Missing category in catalog
    ans_cat = render_template_response(
        QueryState(
            trace_id="t-fb-1",
            raw_query="tủ lạnh báo lỗi F1",
            normalized_query="tủ lạnh báo lỗi F1",
            strategy=QueryStrategy.FALLBACK,
            source_selection_warnings=["no_documents_for_category:refrigerator"],
        )
    )
    assert "tủ lạnh" in ans_cat.casefold()
    assert "chưa có tài liệu" in ans_cat.casefold()

    # 2. Brand + category mismatch
    ans_mismatch = render_template_response(
        QueryState(
            trace_id="t-fb-2",
            raw_query="điều hòa LG báo lỗi H12",
            normalized_query="điều hòa LG báo lỗi H12",
            strategy=QueryStrategy.FALLBACK,
            source_selection_warnings=["brand_category_mismatch:LG:air_conditioner"],
        )
    )
    assert "lg" in ans_mismatch.casefold()
    assert "điều hòa" in ans_mismatch.casefold()
    assert "chưa có tài liệu" in ans_mismatch.casefold()

    # 3. Scoped error_code NOT_FOUND after Layer 7 retrieval
    ans_err = render_template_response(
        QueryState(
            trace_id="t-fb-3",
            raw_query="Máy giặt lg thinq của tôi đang báo lỗi E10",
            normalized_query="Máy giặt lg thinq của tôi đang báo lỗi E10",
            strategy=QueryStrategy.SINGLE_SOURCE,
            requires_retrieval=True,
            resolved_entities=[
                EntityResolutionItem(
                    entity_type="brand",
                    original_value="lg",
                    canonical_value="LG",
                    match_type="exact",
                    confidence=1.0,
                    is_confirmed=True,
                ),
                EntityResolutionItem(
                    entity_type="error_code",
                    original_value="E10",
                    canonical_value="E10",
                    match_type="exact",
                    confidence=1.0,
                    is_confirmed=True,
                ),
            ],
        )
    )
    assert "không ghi nhận mã lỗi e10" in ans_err.casefold()
    assert "lg" in ans_err.casefold()
    assert "Xác nhận tạo phiếu" in ans_err
