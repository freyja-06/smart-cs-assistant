"""Layer 2A: weighted deterministic intent classifier with multi-intent support."""

import re

from app.services.orchestration.state import IntentType
from app.services.query_engine.entity_extractor import ExtractedEntities
from pydantic import BaseModel, Field

_GREETING_EXACT: frozenset[str] = frozenset(
    {
        "xin chào",
        "chào bạn",
        "chào",
        "hello",
        "hi",
        "hey",
        "chào shop",
        "chào ad",
        "cảm ơn",
        "cảm ơn bạn",
        "thank you",
        "thanks",
    }
)
_INTENT_RULES: dict[IntentType, tuple[tuple[re.Pattern[str], float], ...]] = {
    IntentType.ACTION_REQUEST: (
        (
            re.compile(
                r"\b(?:tạo\s+(?:phiếu|ticket)|gửi\s+yêu\s+cầu\s+hỗ\s+trợ|"
                r"chuyển\s+nhân\s+viên|gặp\s+nhân\s+viên|nhân\s+viên\s+hỗ\s+trợ|liên\s+hệ\s+kỹ\s+thuật\s+viên|"
                r"create\s+ticket)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.96,
        ),
    ),
    IntentType.OUT_OF_DOMAIN: (
        (
            re.compile(
                r"\b(?:giá\s+bán|bao\s+nhiêu\s+tiền|khuyến\s+mãi|giảm\s+giá|"
                r"mua\s+ở\s+đâu|địa\s+chỉ\s+trung\s+tâm|trung\s+tâm\s+bảo\s+hành\s+gần|"
                r"thời\s+tiết|chứng\s+khoán|lò\s+vi\s+sóng)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.90,
        ),
    ),
    IntentType.WARRANTY: (
        (
            re.compile(
                r"\b(?:bảo\s+hành|chính\s+sách\s+bảo\s+hành|đổi\s+mới|đổi\s+trả|"
                r"hoàn\s+tiền|phí\s+đổi|phí\s+trả|thời\s+hạn\s+bảo\s+hành|warranty)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.94,
        ),
    ),
    IntentType.COMPARISON: (
        (
            re.compile(
                r"\b(?:so\s+sánh|khác\s+nhau|khác\s+gì|nên\s+chọn|cái\s+nào\s+hơn|"
                r"giữa\s+.+\s+và\s+|compare|versus|vs\.?)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.90,
        ),
    ),
    IntentType.ERROR_CODE_LOOKUP: (
        (
            re.compile(
                r"\b(?:mã\s+lỗi|báo\s+lỗi|lỗi|error\s+code)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.85,
        ),
    ),
    IntentType.TROUBLESHOOTING: (
        (
            re.compile(
                r"\b(?:không\s+chạy|không\s+hoạt\s+động|không\s+xả|không\s+lạnh|"
                r"rò\s+nước|chảy\s+nước|kêu\s+to|rung\s+lắc|tiếng\s+ồn|tiếng\s+nước|"
                r"phun\s+sương|quạt\s+dừng|xử\s+lý\s+sự\s+cố|khắc\s+phục|sự\s+cố|"
                r"bị\s+gì|nguyên\s+nhân)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.86,
        ),
    ),
    IntentType.MANUAL_USAGE: (
        (
            re.compile(
                r"\b(?:hướng\s+dẫn|cách\s+dùng|cách\s+sử\s+dụng|vệ\s+sinh|chế\s+độ|"
                r"nướng|chiên|làm\s+sữa\s+chua|thời\s+gian\s+nấu|cài\s+đặt|sử\s+dụng)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.84,
        ),
    ),
    IntentType.SPECIFICATION: (
        (
            re.compile(
                r"\b(?:thông\s+số|dung\s+tích|công\s+suất|kích\s+thước|trọng\s+lượng|"
                r"tối\s+đa\s+bao\s+nhiêu|gram|kg|lít|watt)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.84,
        ),
    ),
}


class IntentClassificationResult(BaseModel):
    intent: IntentType
    secondary_intents: list[IntentType] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


def classify_intent(  # noqa: C901
    normalized_query: str,
    extracted_entities: ExtractedEntities,
) -> IntentClassificationResult:  # noqa: C901
    """Classify primary intent, secondary intents, and calibrated confidence."""
    lowered = normalized_query.casefold().strip(" ?!.,;:")
    has_product_signal = bool(
        extracted_entities.brands
        or extracted_entities.models
        or extracted_entities.error_codes
    )

    if lowered in _GREETING_EXACT and not has_product_signal:
        return IntentClassificationResult(intent=IntentType.GREETING, confidence=0.98)

    scores: dict[IntentType, float] = {}
    for intent_type, rules in _INTENT_RULES.items():
        best = 0.0
        for pattern, weight in rules:
            if pattern.search(normalized_query):
                best = max(best, weight)
        if best > 0.0:
            scores[intent_type] = best

    if extracted_entities.error_codes:
        scores[IntentType.ERROR_CODE_LOOKUP] = max(
            scores.get(IntentType.ERROR_CODE_LOOKUP, 0.0), 0.96
        )

    if len(extracted_entities.models) >= 2 and IntentType.COMPARISON not in scores:
        if any(
            kw in lowered
            for kw in ("và", "giữa", "hơn", "khác", "phù hợp", "tối đa", "bao lâu")
        ):
            scores[IntentType.COMPARISON] = 0.88

    if not scores:
        if has_product_signal:
            return IntentClassificationResult(
                intent=IntentType.MANUAL_USAGE, confidence=0.60
            )
        return IntentClassificationResult(intent=IntentType.UNKNOWN, confidence=0.35)

    priority = [
        IntentType.ACTION_REQUEST,
        IntentType.ERROR_CODE_LOOKUP,
        IntentType.COMPARISON,
        IntentType.WARRANTY,
        IntentType.TROUBLESHOOTING,
        IntentType.MANUAL_USAGE,
        IntentType.SPECIFICATION,
        IntentType.OUT_OF_DOMAIN,
    ]
    ranked = sorted(
        scores.items(),
        key=lambda item: (
            -item[1],
            priority.index(item[0]) if item[0] in priority else 99,
        ),
    )
    primary_intent, primary_score = ranked[0]
    secondary = [
        intent_type
        for intent_type, score in ranked[1:]
        if score >= 0.80
        and intent_type not in {IntentType.OUT_OF_DOMAIN, IntentType.GREETING}
    ]
    return IntentClassificationResult(
        intent=primary_intent,
        secondary_intents=secondary,
        confidence=round(primary_score, 4),
    )
