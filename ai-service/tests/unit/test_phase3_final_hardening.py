"""Regression locks for the final Phase 3 hardening pass."""

import pytest
from app.services.orchestration import decision_engine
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
from app.services.query_engine.query_normalizer import normalize_query_text


def _classify(query: str):
    normalized = normalize_query_text(query)
    return classify_intent(normalized, extract_entities(query, normalized))


def _confirmed(entity_type: str, value: str) -> EntityResolutionItem:
    return EntityResolutionItem(
        entity_type=entity_type,
        original_value=value,
        canonical_value=value,
        match_type="exact",
        confidence=1.0,
        is_confirmed=True,
    )


def _state_with_confirmed_entities(
    query: str,
    *,
    intent: IntentType,
    brand: str,
    model: str,
) -> QueryState:
    normalized = normalize_query_text(query)
    return QueryState(
        trace_id="final-hardening",
        raw_query=query,
        normalized_query=normalized,
        intent=intent,
        extracted_brands=[brand],
        extracted_models=[model],
        resolved_entities=[
            _confirmed("brand", brand),
            _confirmed("product_model", model),
        ],
    )


def test_commercial_ood_detector_excludes_return_and_stand_queries():
    assert (
        decision_engine._is_commercial_ood(
            "Giá bán nồi chiên Philips HD9252/90 hôm nay bao nhiêu?"
        )
        is True
    )
    assert (
        decision_engine._is_commercial_ood("Giá đỡ ống xả máy giặt LG dùng thế nào?")
        is False
    )
    assert (
        decision_engine._is_commercial_ood("Chính sách đổi trả máy giặt LG thế nào?")
        is False
    )


def test_commercial_ood_blocks_retrieval_even_with_confirmed_entities():
    state = _state_with_confirmed_entities(
        "Giá bán nồi chiên Philips HD9252/90 hôm nay bao nhiêu?",
        intent=IntentType.OUT_OF_DOMAIN,
        brand="Philips",
        model="HD9252/90",
    )

    result = decision_engine.decide_strategy(state)

    assert result.strategy is QueryStrategy.OUT_OF_DOMAIN_RESPONSE
    assert result.requires_retrieval is False


def test_unknown_followup_inherits_history_and_routes_to_manual_usage():
    query = "Áp lực nước tối thiểu là bao nhiêu?"
    normalized = normalize_query_text(query)
    state = QueryState(
        trace_id="unknown-followup",
        raw_query=query,
        normalized_query=normalized,
        history=[{"role": "user", "content": "Tôi dùng máy giặt LG F2515SNTG."}],
        intent=IntentType.UNKNOWN,
    )

    update = resolve_conversation_context(state)

    assert update.resolved_from_history is True
    assert update.extracted_brands == ["LG"]
    assert update.extracted_models == ["F2515SNTG"]
    assert update.intent is IntentType.MANUAL_USAGE


@pytest.mark.parametrize(
    "intent",
    [IntentType.GREETING, IntentType.OUT_OF_DOMAIN, IntentType.ACTION_REQUEST],
)
def test_blocked_intents_do_not_inherit_history(intent):
    query = "Thế còn cái này thì sao?"
    state = QueryState(
        trace_id="blocked-inheritance",
        raw_query=query,
        normalized_query=normalize_query_text(query),
        history=[{"role": "user", "content": "Tôi dùng máy giặt LG F2515SNTG."}],
        intent=intent,
    )

    update = resolve_conversation_context(state)

    assert update.resolved_from_history is False
    assert update.extracted_brands == []
    assert update.extracted_models == []


@pytest.mark.parametrize(
    "query",
    [
        "Tôi không muốn khiếu nại, chỉ hỏi chính sách đổi trả.",
        "Tôi không muốn nhân viên gọi lại, chỉ cần hướng dẫn vệ sinh.",
        "Tôi chưa muốn tạo ticket.",
        "Tôi chưa lập phiếu khiếu nại.",
    ],
)
def test_natural_negative_action_phrases_are_not_action_requests(query):
    assert _classify(query).intent is not IntentType.ACTION_REQUEST


def test_positive_action_request_is_still_action_request():
    assert _classify("Tôi muốn tạo ticket.").intent is IntentType.ACTION_REQUEST


@pytest.mark.parametrize(
    "query, expected_codes",
    [
        ("Màn hình hiện mã 1E0.", ["1E0"]),
        ("Máy hiển thị mã 1E0.", ["1E0"]),
        ("Máy báo lỗi 1E0.", ["1E0"]),
        ("Máy hiển thị mã 1E.", ["1E"]),
    ],
)
def test_display_anchors_extract_numeric_leading_error_codes(query, expected_codes):
    normalized = normalize_query_text(query)
    entities = extract_entities(query, normalized)

    assert entities.error_codes == expected_codes


def test_numeric_error_code_pattern_still_rejects_measurement_units():
    query = "mã lỗi 2V 5A 10W 24H 2L 5G 15KG 220V 50HZ"
    normalized = normalize_query_text(query)
    entities = extract_entities(query, normalized)

    assert entities.error_codes == []
