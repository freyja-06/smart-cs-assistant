"""Layer 2A: weighted deterministic intent classifier with multi-intent support."""

import re

from app.services.orchestration.state import IntentType
from app.services.query_engine.entity_extractor import ExtractedEntities
from app.services.query_engine.query_normalizer import (
    compile_folded_regex,
    fold_query_text,
)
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
        "rất vui được gặp bạn",
        "bạn ơi",
    }
)

_DOC_ABOUT_ACTION_RE = re.compile(
    r"\b(?:tài\s+liệu|hướng\s+dẫn\s+cách|trong\s+tài\s+liệu\s+có)\b",
    re.IGNORECASE | re.UNICODE,
)
_NEGATED_ACTION_RE = re.compile(
    r"\b(?:không\s+muốn\s+(?:gặp\s+nhân\s+viên|tạo\s+ticket|gọi\s+kỹ\s+thuật)|"
    r"không\s+cần\s+chuyển|giải\s+thích\s+cụm\s+từ|đang\s+viết\s+tài\s+liệu|"
    r"có\s+cần\s+gọi\s+kỹ\s+thuật\s+không|"
    r"trong\s+ví\s+dụ\s+thôi|chỉ\s+là\s+ví\s+dụ)\b",
    re.IGNORECASE | re.UNICODE,
)
_ACTION_NON_REQUEST_GUARD_RE = re.compile(
    r"\b(?:"
    r"(?:không\s+cần|không\s+muốn|chưa\s+cần|không\s+yêu\s+cầu|"
    r"không\s+thực\s+hiện|đừng)\s+(?:tạo|mở|gửi|chuyển|đặt\s+lịch|"
    r"gọi\s+lại|gọi\s+kỹ\s+thuật|gặp\s+nhân\s+viên)|"
    r"không\s+mở\s+phiếu|(?:đã\s+tạo\s+ticket|đã\s+mở\s+phiếu|"
    r"đã\s+gọi\s+lại|đã\s+đặt\s+lịch)|nếu\s+cần\s+thì\s+có\s+thể\s+gọi|"
    r"khi\s+nào\s+nên\s+chuyển|có\s+(?:nên|cần)\s+(?:tạo\s+ticket|"
    r"gọi\s+kỹ\s+thuật)|trong\s+ví\s+dụ|chỉ\s+là\s+ví\s+dụ|"
    r"trong\s+hướng\s+dẫn\s+có\s+câu|giải\s+thích\s+cụm\s+từ|"
    r"đang\s+viết\s+tài\s+liệu)\b",
    re.IGNORECASE | re.UNICODE,
)
_META_WRITING_OUT_OF_DOMAIN_RE = re.compile(
    r"\b(?:viết\s+email|sửa\s+câu\s+văn|phân\s+tích\s+câu|"
    r"về\s+mặt\s+ngữ\s+pháp|soạn\s+giúp\s+tôi\s+tin\s+nhắn)\b",
    re.IGNORECASE | re.UNICODE,
)
_NEGATED_ERROR_RE = re.compile(
    r"\b(?:không\s+báo\s+lỗi|đừng\s+tra\s+mã\s+lỗi)\b",
    re.IGNORECASE | re.UNICODE,
)
_QUOTED_TEXT_RE = re.compile(
    r"(?:“[^”]*”|‘[^’]*’|\"[^\"]*\"|'[^']*')",
    re.UNICODE,
)
_PUNCT_FOR_GREETING_RE = re.compile(r"[^\w\s]+", re.UNICODE)

_DOC_ABOUT_ACTION_RE_FOLDED = compile_folded_regex(_DOC_ABOUT_ACTION_RE)
_NEGATED_ACTION_RE_FOLDED = compile_folded_regex(_NEGATED_ACTION_RE)
_ACTION_NON_REQUEST_GUARD_RE_FOLDED = compile_folded_regex(_ACTION_NON_REQUEST_GUARD_RE)
_META_WRITING_OUT_OF_DOMAIN_RE_FOLDED = compile_folded_regex(
    _META_WRITING_OUT_OF_DOMAIN_RE
)
_NEGATED_ERROR_RE_FOLDED = compile_folded_regex(_NEGATED_ERROR_RE)

_FOLDED_GREETING_RE = re.compile(
    r"^(?:xin\s+chao|chao(?:\s+(?:ban|shop|ad|em|anh|chi))?|"
    r"hello|hi|hey|alo)(?:\s+(?:ban|shop|ad|nhe|nha|a|co\s+ai\s+o\s+do\s+khong|"
    r"minh\s+can\s+hoi(?:\s+chut)?|cho\s+minh\s+hoi(?:\s+chut)?))?$",
    re.IGNORECASE,
)
_FOLDED_SOCIAL_OPENER_RE = re.compile(
    r"^(?:"
    r"(?:ad|shop|bot|ban|em|anh|chi)\s+oi"
    r"|co\s+(?:nhan\s+vien|ai)\s+(?:tu\s+van|ho\s+tro)(?:\s+khong)?"
    r"|chao\s+buoi\s+(?:sang|chieu|toi)"
    r"|he\s+lo(?:\s+bot\s+oi)?"
    r"|minh\s+moi\s+vao(?:\s+chao\s+ban)?"
    r"|ban\s+oi\s+cho\s+hoi(?:\s+chut)?"
    r")(?:\s+(?:oi|a|nhe|nha|ban|shop|ad|em|anh|chi|bot))?$",
    re.IGNORECASE,
)

_INTENT_RULES: dict[IntentType, tuple[tuple[re.Pattern[str], float], ...]] = {
    IntentType.ACTION_REQUEST: (
        (
            re.compile(
                r"\b(?:tạo\s+(?:giúp\s+tôi\s+)?(?:một\s+)?(?:ticket|phiếu|yêu\s+cầu)|"
                r"đăng\s+ký\s+(?:giúp\s+tôi\s+)?(?:một\s+)?(?:lịch|kỹ\s+thuật\s+viên|sửa\s+chữa|yêu\s+cầu)|"
                r"nhờ\s+(?:kỹ\s+thuật|trung\s+tâm|nhân\s+viên|chuyển)|"
                r"chuyển\s+(?:bộ\s+phận|trường\s+hợp|yêu\s+cầu|cuộc\s+trò\s+chuyện|tôi)|"
                r"báo\s+sự\s+cố\s+với\s+trung\s+tâm|yêu\s+cầu\s+hỗ\s+trợ\s+tại\s+nhà|"
                r"hỗ\s+trợ\s+trực\s+tiếp\s+từ\s+nhân\s+viên|kỹ\s+thuật\s+đến\s+kiểm\s+tra|"
                r"người\s+thật\s+tư\s+vấn|sắp\s+xếp\s+người\s+đến\s+kiểm\s+tra|"
                r"tạo\s+(?:phiếu|ticket|yêu\s+cầu\s+hỗ\s+trợ|yêu\s+cầu\s+bảo\s+hành)|"
                r"mở\s+(?:ticket|phiếu(?:\s+bảo\s+trì|\s+hỗ\s+trợ|\s+sửa\s+chữa)?)|"
                r"mở\s+(?:một\s+)?ticket|mở\s+phiếu\s+tiếp\s+nhận|"
                r"mở\s+yêu\s+cầu\s+(?:bảo\s+trì|sửa\s+chữa|hỗ\s+trợ|bảo\s+hành)|"
                r"tiếp\s+nhận\s+yêu\s+cầu\s+sửa\s+chữa|"
                r"gửi\s+yêu\s+cầu\s+(?:hỗ\s+trợ|kỹ\s+thuật)|yêu\s+cầu\s+kỹ\s+thuật|"
                r"yêu\s+cầu\s+kiểm\s+tra\s+thiết\s+bị\s+tại\s+nhà|"
                r"yêu\s+cầu\s+hỗ\s+trợ\s+trực\s+tiếp|xin\s+nhân\s+viên\s+phụ\s+trách|đổi\s+lịch|"
                r"báo\s+sự\s+cố\s+thiết\s+bị|phiếu\s+bảo\s+trì|"
                r"(?:đăng\s+ký|đặt|xin|tạo)\s+(?:lịch(?:\s+hẹn|\s+bảo\s+trì|\s+bảo\s+hành|"
                r"\s+kỹ\s+thuật|\s+để\s+kỹ\s+thuật\s+viên)?|"
                r"một\s+yêu\s+cầu\s+dịch\s+vụ|"
                r"yêu\s+cầu\s+(?:bảo\s+hành|hỗ\s+trợ|dịch\s+vụ))|"
                r"muốn\s+yêu\s+cầu\s+(?:bảo\s+hành|hỗ\s+trợ|dịch\s+vụ|"
                r"sửa(?:\s+chữa)?|kiểm\s+tra|bảo\s+trì)|"
                r"khiếu\s+nại(?:\s+(?:về\s+)?dịch\s+vụ)?|"
                r"nói\s+chuyện\s+với\s+nhân\s+viên|"
                r"chuyển\s+(?:tôi|cuộc\s+trò\s+chuyện|trường\s+hợp|yêu\s+cầu|sang|cho|"
                r"nhân\s+viên|(?:yêu\s+cầu|trường\s+hợp)?(?:\s+này)?\s*"
                r"(?:cho|đến)\s+(?:bộ\s+phận(?:\s+(?:kỹ\s+thuật|bảo\s+hành))?|nhân\s+viên))|"
                r"kết\s+nối\s+(?:tôi\s+)?với\s+(?:tổng\s+đài\s+viên|nhân\s+viên|kỹ\s+thuật)|"
                r"gặp\s+(?:nhân\s+viên|kỹ\s+thuật|người\s+thật)|"
                r"(?:được\s+)?gọi\s+lại|"
                r"(?:nhờ\s+)?(?:người\s+phụ\s+trách|"
                r"bộ\s+phận\s+(?:bảo\s+hành|kỹ\s+thuật)|"
                r"nhân\s+viên(?:\s+bảo\s+hành|\s+kỹ\s+thuật)?|kỹ\s+thuật\s+viên)"
                r"\s+(?:liên\s+hệ|gọi\s+lại|hỗ\s+trợ)|"
                r"sắp\s+xếp\s+người\s+đến\s+nhà|nhân\s+viên\s+đến\s+kiểm\s+tra|"
                r"(?:gặp|cần)\s+(?:nhân\s+viên|người\s+thật)|"
                r"không\s+muốn\s+trao\s+đổi\s+với\s+chatbot|"
                r"(?:nhân\s+viên|kỹ\s+thuật\s+viên|bên\s+kỹ\s+thuật|"
                r"bộ\s+phận\s+chăm\s+sóc\s+khách\s+hàng)\s+"
                r"(?:gọi\s+lại|liên\s+hệ|hỗ\s+trợ)|"
                r"gọi\s+(?:lại\s+)?cho\s+tôi|"
                r"liên\s+hệ\s+(?:kỹ\s+thuật\s+viên|trung\s+tâm\s+dịch\s+vụ)|"
                r"create\s+ticket)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.97,
        ),
    ),
    IntentType.OUT_OF_DOMAIN: (
        (
            re.compile(
                r"\b(?:giá\s+bán|bao\s+nhiêu\s+tiền|khuyến\s+mãi|giảm\s+giá|"
                r"mua\s+ở\s+đâu|địa\s+chỉ\s+trung\s+tâm|trung\s+tâm\s+bảo\s+hành\s+gần|"
                r"thời\s+tiết|chứng\s+khoán|"
                r"bài\s+thơ|định\s+luật|đạo\s+hàm|tích\s+phân|bóng\s+đá|"
                r"lịch\s+sử\s+(?:thế\s+giới|việt\s+nam|loài\s+người|chiến\s+tranh|"
                r"các\s+triều\s+đại|nhân\s+loại)|"
                r"giá\s+vàng|tỷ\s+giá|du\s+lịch|nấu\s+ăn|quốc\s+gia|chiến\s+tranh|"
                r"thế\s+chiến|lập\s+trình|thuật\s+toán|world\s+cup|thể\s+thao)\b",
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
                r"\b(?:so\s+sánh|so\s+kè|khác\s+nhau|khác\s+gì|khác\s+biệt|"
                r"nên\s+chọn|chọn\s+một\s+trong\s+hai|cái\s+nào\s+hơn|"
                r"mẫu\s+nào\s+phù\s+hợp\s+hơn|giữa\s+.+\s+và\s+|compare|versus|vs\.?)\b",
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
                r"\b(?:chạy\s+liên\s+tục\s+không\s+ngắt|màn\s+hình\s+không\s+hiển\s+thị|"
                r"phát\s+ra\s+khói|bốc\s+khói|không\s+cấp\s+nước|"
                r"không\s+chạy|không\s+hoạt\s+động|không\s+xả|không\s+lạnh|"
                r"không\s+lên\s+nguồn|mất\s+nguồn|không\s+nóng|không\s+làm\s+mát|"
                r"làm\s+lạnh\s+yếu|không\s+vắt|không\s+nhận\s+điều\s+khiển|"
                r"mùi\s+khét|nóng\s+bất\s+thường|tiếng\s+bíp|lạch\s+cạch|rung\s+mạnh|"
                r"dừng\s+đột\s+ngột|chạy\s+yếu|tái\s+diễn|vẫn\s+còn|vẫn\s+vậy|"
                r"lại\s+xuất\s+hiện|tình\s+trạng\s+(?:cũ|này)|như\s+lần\s+trước|"
                r"cách\s+cũ|xử\s+lý\s+(?:tiếp|sao|thế\s+nào)|"
                r"kiểm\s+tra\s+(?:gì\s+trước|bộ\s+phận\s+nào)|bước\s+tiếp\s+theo|"
                r"hoạt\s+động\s+lại|mã\s+đó\s+có\s+nghiêm\s+trọng|"
                r"có\s+cần\s+gọi\s+kỹ\s+thuật\s+không|"
                r"rò\s+nước|chảy\s+nước|kêu\s+to|rung\s+lắc|tiếng\s+ồn|tiếng\s+nước|"
                r"phun\s+sương|quạt\s+dừng|xử\s+lý\s+sự\s+cố|khắc\s+phục|sự\s+cố|"
                r"bị\s+gì|nguyên\s+nhân|tự\s+ngắt|tự\s+tắt|lúc\s+chạy\s+lúc\s+không|"
                r"tiếng\s+kêu\s+lạ|không\s+phản\s+hồi|vẫn\s+không\s+(?:thay\s+đổi|được)|"
                r"do\s+nguồn\s+điện|nhấp\s+nháy\s+đèn|bị\s+lỗi\s+đó|"
                r"sửa\s+(?:lỗi|thế\s+nào)|giờ\s+xử\s+lý\s+sao|màn\s+hình\s+bị\s+mờ)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.86,
        ),
    ),
    IntentType.MANUAL_USAGE: (
        (
            re.compile(
                r"\b(?:hướng\s+dẫn|cách\s+dùng|cách\s+sử\s+dụng|vệ\s+sinh|chế\s+độ|"
                r"nướng|chiên|làm\s+sữa\s+chua|thời\s+gian\s+nấu|cài\s+đặt|sử\s+dụng|"
                r"thao\s+tác|tháo|khay|hẹn\s+giờ|reset|lắp\s+đặt|manual|sách\s+hướng\s+dẫn)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.84,
        ),
    ),
    IntentType.SPECIFICATION: (
        (
            re.compile(
                r"\b(?:thông\s+số|dung\s+tích|công\s+suất|kích\s+thước|trọng\s+lượng|"
                r"khối\s+lượng|điện\s+áp|dòng\s+điện|môi\s+chất\s+lạnh|btu|"
                r"catalogue|catalog|tối\s+đa\s+bao\s+nhiêu|gram|kg|lít|watt)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.85,
        ),
    ),
}

_FOLDED_INTENT_RULES: dict[IntentType, tuple[tuple[re.Pattern[str], float], ...]] = {
    intent_type: tuple(
        (compile_folded_regex(pattern), weight) for pattern, weight in rules
    )
    for intent_type, rules in _INTENT_RULES.items()
}


class IntentClassificationResult(BaseModel):
    intent: IntentType
    secondary_intents: list[IntentType] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


def _matches_guard(
    accented_pattern: re.Pattern[str],
    folded_pattern: re.Pattern[str],
    normalized_query: str,
    folded_query: str,
) -> bool:
    return bool(
        accented_pattern.search(normalized_query) or folded_pattern.search(folded_query)
    )


def classify_intent(  # noqa: C901
    normalized_query: str,
    extracted_entities: ExtractedEntities,
) -> IntentClassificationResult:
    """Classify primary intent, secondary intents, and calibrated confidence."""
    folded_query = fold_query_text(normalized_query)
    lowered = normalized_query.casefold().strip(" ?!.,;:")
    folded_lowered = folded_query.casefold()
    greeting_text = " ".join(
        _PUNCT_FOR_GREETING_RE.sub(" ", folded_query.casefold()).split()
    )
    has_product_signal = bool(
        extracted_entities.brands
        or extracted_entities.models
        or extracted_entities.error_codes
    )

    if lowered in _GREETING_EXACT and not has_product_signal:
        return IntentClassificationResult(intent=IntentType.GREETING, confidence=0.98)
    if (
        not has_product_signal
        and len(greeting_text.split()) <= 8
        and (
            _FOLDED_GREETING_RE.match(greeting_text)
            or _FOLDED_SOCIAL_OPENER_RE.match(greeting_text)
        )
    ):
        return IntentClassificationResult(intent=IntentType.GREETING, confidence=0.98)

    rule_text = _QUOTED_TEXT_RE.sub(" ", normalized_query)
    folded_rule_text = _QUOTED_TEXT_RE.sub(" ", folded_query)
    scores: dict[IntentType, float] = {}
    for intent_type, rules in _INTENT_RULES.items():
        best = 0.0
        for pattern, weight in rules:
            if pattern.search(rule_text):
                best = max(best, weight)
        for folded_pattern, weight in _FOLDED_INTENT_RULES[intent_type]:
            if folded_pattern.search(folded_rule_text):
                best = max(best, weight)
        if best > 0.0:
            scores[intent_type] = best

    doc_about_action = _matches_guard(
        _DOC_ABOUT_ACTION_RE,
        _DOC_ABOUT_ACTION_RE_FOLDED,
        normalized_query,
        folded_query,
    )
    negated_action = _matches_guard(
        _NEGATED_ACTION_RE,
        _NEGATED_ACTION_RE_FOLDED,
        normalized_query,
        folded_query,
    )
    if doc_about_action or negated_action:
        scores.pop(IntentType.ACTION_REQUEST, None)
        if doc_about_action:
            scores[IntentType.MANUAL_USAGE] = max(
                scores.get(IntentType.MANUAL_USAGE, 0.0), 0.90
            )

    if _matches_guard(
        _ACTION_NON_REQUEST_GUARD_RE,
        _ACTION_NON_REQUEST_GUARD_RE_FOLDED,
        normalized_query,
        folded_query,
    ):
        scores.pop(IntentType.ACTION_REQUEST, None)
    if _matches_guard(
        _META_WRITING_OUT_OF_DOMAIN_RE,
        _META_WRITING_OUT_OF_DOMAIN_RE_FOLDED,
        normalized_query,
        folded_query,
    ):
        scores.pop(IntentType.ACTION_REQUEST, None)
        scores[IntentType.OUT_OF_DOMAIN] = 0.95

    if (
        _matches_guard(
            _NEGATED_ERROR_RE,
            _NEGATED_ERROR_RE_FOLDED,
            normalized_query,
            folded_query,
        )
        and not extracted_entities.error_codes
    ):
        scores.pop(IntentType.ERROR_CODE_LOOKUP, None)

    if extracted_entities.error_codes:
        scores[IntentType.ERROR_CODE_LOOKUP] = max(
            scores.get(IntentType.ERROR_CODE_LOOKUP, 0.0), 0.96
        )

    if len(extracted_entities.models) >= 2 or len(extracted_entities.brands) >= 2:
        if IntentType.COMPARISON in scores:
            scores[IntentType.COMPARISON] = max(scores[IntentType.COMPARISON], 0.95)
        else:
            accented_keywords = (
                "và",
                "giữa",
                "hay",
                "hơn",
                "khác",
                "phù hợp",
                "tối đa",
                "bao lâu",
            )
            folded_keywords = (
                "va",
                "giua",
                "hon",
                "khac",
                "phu hop",
                "toi da",
                "bao lau",
            )
            if any(kw in lowered for kw in accented_keywords) or any(
                kw in folded_lowered for kw in folded_keywords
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
