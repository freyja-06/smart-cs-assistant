"""Regression locks for Phase 0-1-2 generalized CSKH patterns."""

import pytest
from app.services.orchestration.state import IntentType, QueryState
from app.services.query_engine.conversation_resolver import resolve_conversation_context
from app.services.query_engine.entity_extractor import extract_entities
from app.services.query_engine.intent_classifier import classify_intent
from app.services.query_engine.query_normalizer import normalize_query_text


@pytest.mark.parametrize(
    "query",
    [
        "Tôi muốn đăng ký lịch để kỹ thuật viên đến kiểm tra.",
        "Cho tôi xin lịch hẹn với trung tâm bảo hành.",
        "Nhờ bên kỹ thuật liên hệ lại trong hôm nay.",
        "Tôi cần người thật hỗ trợ.",
        "Hãy mở phiếu bảo trì.",
        "Tôi muốn khiếu nại về dịch vụ sửa chữa.",
    ],
)
def test_action_variations_are_action_requests(query):
    normalized = normalize_query_text(query)
    entities = extract_entities(query, normalized)
    result = classify_intent(normalized, entities)
    assert result.intent is IntentType.ACTION_REQUEST


@pytest.mark.parametrize(
    "query",
    [
        "Đừng tra mã lỗi E5; tôi chỉ hỏi cách vệ sinh máy.",
        "Máy không báo lỗi, tôi chỉ muốn biết điện áp của Philips HD9252/90.",
        "Tôi không muốn gặp nhân viên; chỉ cần hướng dẫn reset LG T2310VBTN.",
        "Tôi nói 'gọi kỹ thuật' trong ví dụ thôi; hãy giải thích mã H11 trên Panasonic CS-XU9BKH-8.",
    ],
)
def test_negation_and_quotes_do_not_create_false_entities_or_actions(query):
    normalized = normalize_query_text(query)
    entities = extract_entities(query, normalized)
    result = classify_intent(normalized, entities)
    assert "E5" not in entities.error_codes
    assert result.intent is not IntentType.ACTION_REQUEST


@pytest.mark.parametrize(
    "query",
    [
        "Tôi chưa rõ mã máy.",
        "Cái máy hôm trước bị lỗi ấy.",
        "Model này có dùng được phụ kiện kia không?",
    ],
)
def test_uncertainty_and_orphan_reference_require_clarification(query):
    normalized = normalize_query_text(query)
    entities = extract_entities(query, normalized)
    result = classify_intent(normalized, entities)
    state = QueryState(
        trace_id="hardening-test",
        raw_query=query,
        normalized_query=normalized,
        intent=result.intent,
    )
    update = resolve_conversation_context(state)
    assert update.requires_clarification is True
