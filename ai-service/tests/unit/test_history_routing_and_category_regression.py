"""Regression tests for assistant self-poisoning, follow-up routing & category isolation."""

import asyncio
from datetime import datetime, timezone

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
from app.services.query_engine.query_normalizer import normalize_query_text


def _make_catalog(include_washer: bool = True) -> DocumentCatalogCache:
    entries = [
        DocumentCatalogEntry(
            document_id="doc-ac-u12",
            file_name="Manual_5_Panasonic_U.pdf",
            normalized_file_name="manual 5 panasonic u",
            doc_type="manual",
            status="completed",
            retrieval_ready=True,
            brand="Panasonic",
            manufacturer="Panasonic",
            product_model="CU/CS-U12BKH-8",
            category="air_conditioner",
            section_titles=["Bảng Mã Lỗi", "Troubleshooting"],
            total_chunks=1,
            indexed_chunks=1,
        ),
        DocumentCatalogEntry(
            document_id="doc-ac-xu9",
            file_name="Manual_4_Panasonic_XU.pdf",
            normalized_file_name="manual 4 panasonic xu",
            doc_type="manual",
            status="completed",
            retrieval_ready=True,
            brand="Panasonic",
            manufacturer="Panasonic",
            product_model="CU/CS-XU9BKH-8",
            category="air_conditioner",
            section_titles=["Bảng Mã Lỗi", "Troubleshooting"],
            total_chunks=1,
            indexed_chunks=1,
        ),
        DocumentCatalogEntry(
            document_id="doc-ac-au9",
            file_name="Manual_6_Panasonic_AU.docx",
            normalized_file_name="manual 6 panasonic au",
            doc_type="manual",
            status="completed",
            retrieval_ready=True,
            brand="Panasonic",
            manufacturer="Panasonic",
            product_model="CU/CS-AU9BKH-8",
            category="air_conditioner",
            section_titles=["Bảng Mã Lỗi"],
            total_chunks=1,
            indexed_chunks=1,
        ),
    ]
    if include_washer:
        entries.append(
            DocumentCatalogEntry(
                document_id="doc-wm-lg",
                file_name="LG_T2310VBTN_Manual.pdf",
                normalized_file_name="lg t2310vbtn manual",
                doc_type="manual",
                status="completed",
                retrieval_ready=True,
                brand="LG",
                manufacturer="LG",
                product_model="T2310VBTN",
                category="washing_machine",
                section_titles=["Bảng mã lỗi máy giặt"],
                total_chunks=1,
                indexed_chunks=1,
            )
        )
    cache = DocumentCatalogCache()
    asyncio.run(
        cache.accept(
            DocumentCatalogSnapshot(
                version="txid:1",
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


def _run_l2_l3_decision(query: str, history: list[dict], cache: DocumentCatalogCache):
    index = cache.get_memory_index()
    norm = normalize_query_text(query)
    ent = extract_entities(query, norm, catalog_index=index)
    cls = classify_intent(norm, ent)
    state = QueryState(
        trace_id="t-reg",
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
    resolved_updates = resolve_entities(state, cache, tuning)
    state = state.model_copy(update=resolved_updates)
    decision = decide_strategy(state, tuning)
    state = state.model_copy(update=decision.model_dump())
    return state, decision


def test_assistant_reply_models_do_not_poison_turn2_history():
    cache = _make_catalog(include_washer=True)
    history = [
        {"role": "user", "content": "máy giăqtj của tôi gặp lỗi h32"},
        {
            "role": "assistant",
            "content": (
                "Các tài liệu điều hòa Panasonic (CU/CS-U12BKH-8, CU/CS-AU9BKH-8, "
                "CU/CS-XU9BKH-8) đều báo H32 là lỗi cảm biến nhiệt độ."
            ),
        },
    ]
    state, decision = _run_l2_l3_decision("điều hòa", history, cache)
    assert state.history_ambiguity_flag is False
    assert state.requires_clarification is False
    assert state.resolved_from_history is True
    assert [c.upper() for c in state.extracted_error_codes] == ["H32"]
    assert state.intent == IntentType.ERROR_CODE_LOOKUP
    assert decision.strategy == QueryStrategy.SINGLE_SOURCE
    assert decision.requires_retrieval is True


def test_turn2_subtask_enriches_inherited_error_code_and_filters_ac_only():
    cache = _make_catalog(include_washer=True)
    history = [
        {"role": "user", "content": "máy giăqtj của tôi gặp lỗi h32"},
        {
            "role": "assistant",
            "content": "CU/CS-U12BKH-8, CU/CS-AU9BKH-8, CU/CS-XU9BKH-8 báo H32.",
        },
    ]
    state, _ = _run_l2_l3_decision("điều hòa", history, cache)
    tasks = decompose_query(state, catalog_index=cache.get_memory_index())
    assert len(tasks) == 1
    assert tasks[0].error_code and tasks[0].error_code.upper() == "H32"
    assert "h32" in tasks[0].query.casefold()
    assert "điều hòa" in tasks[0].query.casefold()

    outcome = select_catalog_sources(tasks[0], cache)
    assert set(outcome.selected_document_ids) == {
        "doc-ac-u12",
        "doc-ac-xu9",
        "doc-ac-au9",
    }
    assert "doc-wm-lg" not in outcome.selected_document_ids


def test_turn1_telex_typo_washing_machine_never_leaks_air_conditioner():
    cache = _make_catalog(include_washer=True)
    for query in ("máy giăqtj của tôi gặp lỗi h32", "may giat bao loi h32"):
        task = QuerySubTask(
            sub_query_id="Q1",
            query=query,
            intent=IntentType.ERROR_CODE_LOOKUP,
            error_code="H32",
        )
        outcome = select_catalog_sources(task, cache)
        assert outcome.selected_document_ids == ["doc-wm-lg"]


def test_strict_category_isolation_returns_empty_when_category_missing():
    cache = _make_catalog(include_washer=False)
    task = QuerySubTask(
        sub_query_id="Q1",
        query="máy giăqtj của tôi gặp lỗi h32",
        intent=IntentType.ERROR_CODE_LOOKUP,
        error_code="H32",
    )
    outcome = select_catalog_sources(task, cache)
    assert outcome.selected_document_ids == []
    assert "no_documents_for_category:washing_machine" in outcome.warnings


def test_category_followup_with_explicit_intent_keeps_that_intent():
    cache = _make_catalog(include_washer=True)
    history = [
        {"role": "user", "content": "máy giặt của tôi gặp lỗi h32"},
        {"role": "assistant", "content": "Bạn kiểm tra cảm biến nhiệt độ."},
    ]
    state, decision = _run_l2_l3_decision("bảo hành điều hòa", history, cache)
    assert state.resolved_from_history is True
    assert [c.upper() for c in state.extracted_error_codes] == ["H32"]
    assert state.intent == IntentType.WARRANTY
    assert decision.strategy == QueryStrategy.CLARIFICATION


def test_user_multi_model_history_still_triggers_clarification():
    cache = _make_catalog(include_washer=True)
    history = [
        {"role": "user", "content": "So sánh CU/CS-U12BKH-8 và CU/CS-XU9BKH-8"},
        {"role": "assistant", "content": "Hai model có công suất khác nhau."},
    ]
    state, decision = _run_l2_l3_decision("Còn cái kia bảo hành sao?", history, cache)
    assert state.history_ambiguity_flag is True
    assert state.requires_clarification is True
    assert decision.strategy == QueryStrategy.CLARIFICATION


def test_clarification_template_separates_bullets_from_closing_sentence():
    state = QueryState(
        trace_id="t-tpl",
        raw_query="HD92",
        normalized_query="HD92",
        strategy=QueryStrategy.CLARIFICATION,
        requires_clarification=True,
        clarification_candidates=["HD9252/90", "HD9270/90"],
    )
    rendered = render_template_response(state)
    assert "- HD9270/90\n\nNếu không có ứng viên đúng" in rendered


def test_generic_machine_error_query_keeps_washer_in_candidate_pool():
    cache = _make_catalog(include_washer=True)
    task = QuerySubTask(
        sub_query_id="Q1",
        query="Máy nhà tôi báo lỗi OE không thoát được nước thì làm sao?",
        intent=IntentType.ERROR_CODE_LOOKUP,
        error_code="OE",
    )
    outcome = select_catalog_sources(task, cache)
    assert "doc-wm-lg" in outcome.selected_document_ids
