"""Regression locks for Phase 3 natural-language intent false positives."""

import pytest
from app.services.orchestration.state import IntentType
from app.services.query_engine.entity_extractor import extract_entities
from app.services.query_engine.intent_classifier import classify_intent
from app.services.query_engine.query_normalizer import normalize_query_text


def _classify(query: str):
    normalized = normalize_query_text(query)
    return classify_intent(normalized, extract_entities(query, normalized))


@pytest.mark.parametrize(
    "query, expected, forbidden_secondary",
    [
        (
            "noi chien hd9252/90 co rua gio bang may rua bat dc ko shop?",
            IntentType.MANUAL_USAGE,
            {IntentType.ERROR_CODE_LOOKUP},
        ),
        (
            "Nồi chiên không dầu Philips được bảo hành trong bao lâu?",
            IntentType.WARRANTY,
            {IntentType.MANUAL_USAGE},
        ),
        (
            "Máy giặt LG mua trên website chính hãng bị lỗi nhà sản xuất "
            "có được đổi trả trong 15 ngày không?",
            IntentType.WARRANTY,
            {IntentType.ERROR_CODE_LOOKUP},
        ),
        (
            "Lắp đặt máy giặt LG ở vị trí nguy hiểm khó tiếp cận thì "
            "chính sách bảo hành LG quy định thế nào?",
            IntentType.WARRANTY,
            {IntentType.MANUAL_USAGE},
        ),
        (
            "Đèn POWER trên điều hòa Panasonic CU/CS-XU9BKH-8 nhấp nháy "
            "trước khi bật có phải bị lỗi không?",
            IntentType.TROUBLESHOOTING,
            {IntentType.ERROR_CODE_LOOKUP},
        ),
    ],
)
def test_intent_false_positives_are_removed(query, expected, forbidden_secondary):
    result = _classify(query)
    assert result.intent is expected
    assert forbidden_secondary.isdisjoint(result.secondary_intents)


@pytest.mark.parametrize(
    "query, expected_secondary",
    [
        (
            "Máy giặt LG T2516DX5G cách giặt đồ lớn và chính sách bảo hành LG ra sao?",
            IntentType.MANUAL_USAGE,
        ),
        (
            "Cho hỏi thông số trọng lượng máy giặt LG F2515SNTG và "
            "điều kiện bảo hành chính hãng",
            IntentType.SPECIFICATION,
        ),
        (
            "dieu hoa panasonic u12bkh chinh nhiet do tiet kiem dien sao "
            "va bao hanh may nam?",
            IntentType.MANUAL_USAGE,
        ),
        (
            "Nồi chiên Philips HD9270/90 giữ ấm bao lâu và thay linh kiện "
            "ngoài có mất bảo hành không?",
            IntentType.MANUAL_USAGE,
        ),
    ],
)
def test_natural_multi_intent_keeps_manual_or_spec_secondary(query, expected_secondary):
    result = _classify(query)
    assert result.intent is IntentType.WARRANTY
    assert expected_secondary in result.secondary_intents


@pytest.mark.parametrize(
    "query, expected",
    [
        ("Xin chào shop, cho mình hỏi chút được không?", IntentType.GREETING),
        ("Cảm ơn bạn nhiều nhé, chúc một ngày tốt lành!", IntentType.GREETING),
        (
            "Chỉ mình công thức nấu phở bò Hà Nội ngon chuẩn vị đi",
            IntentType.OUT_OF_DOMAIN,
        ),
        (
            "Lập ticket bảo hành giúp mình: máy giặt LG F2515SNTG "
            "không xả nước và kêu to",
            IntentType.ACTION_REQUEST,
        ),
        (
            "Gửi yêu cầu sửa chữa máy giặt LG T2516DX5G bị rung lắc mạnh khi vắt",
            IntentType.ACTION_REQUEST,
        ),
        (
            "Lập ticket cho máy giặt nhà mình bị lỗi nhé",
            IntentType.ACTION_REQUEST,
        ),
    ],
)
def test_social_and_action_intents(query, expected):
    assert _classify(query).intent is expected
