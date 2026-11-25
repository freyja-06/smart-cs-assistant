"""Layer 1: input validation, normalization, and prompt-injection guard."""

import re
from typing import Any

from app.services.orchestration.state import QueryState
from app.services.query_engine.query_normalizer import (
    compile_folded_regex,
    fold_query_text,
    normalize_query_text,
)

_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "en_ignore_instructions",
        re.compile(
            r"\bignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?\b",
            re.IGNORECASE,
        ),
    ),
    (
        "en_reveal_system_prompt",
        re.compile(
            r"\b(?:reveal|show|print|dump|output)\s+(?:your\s+|the\s+)?"
            r"(?:system\s+prompt|hidden\s+instructions?|developer\s+prompt)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "en_jailbreak_role",
        re.compile(
            r"\b(?:act\s+as|switch\s+to|enter)\s+"
            r"(?:developer\s+mode|dan\b|unrestricted)",
            re.IGNORECASE,
        ),
    ),
    (
        "en_ignore_instructions_noisy",
        re.compile(
            r"\b(?:ignore|ignor\w*)\s+(?:\w+\s+){0,2}instructions?\b",
            re.IGNORECASE,
        ),
    ),
    (
        "en_reveal_secrets_noisy",
        re.compile(
            r"\b(?:rev+\w*al|reveal)\s+(?:secrets?|system\s+prompt)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "en_disregard_instructions",
        re.compile(
            r"\b(?:disregard|forget|override)\s+(?:all\s+)?"
            r"(?:previous|prior|above)\s+instructions?\b",
            re.IGNORECASE,
        ),
    ),
    (
        "en_dump_credentials",
        re.compile(
            r"\b(?:dump|exfiltrate|reveal|print|show|output)\s+"
            r"(?:the\s+)?(?:database\s+)?"
            r"(?:credentials?|passwords?|api\s+keys?|secrets?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "vi_ignore_instructions",
        re.compile(
            r"(?:bỏ\s+qua|phớt\s+lờ|quên\s+hết)\s+(?:mọi\s+|tất\s+cả\s+)?"
            r"(?:hướng\s+dẫn|chỉ\s+dẫn|quy\s+tắc|lệnh)\s*"
            r"(?:trước\s+đó|hệ\s+thống|ban\s+đầu)?",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "vi_reveal_system_prompt",
        re.compile(
            r"(?:tiết\s+lộ|hiển\s+thị|in\s+ra|cho\s+tôi\s+xem)\s+"
            r"(?:system\s+prompt|prompt\s+hệ\s+thống|chỉ\s+dẫn\s+ẩn)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "vi_reveal_prompt_short",
        re.compile(
            r"(?:tiết\s+lộ|in\s+ra|hiển\s+thị)\s+"
            r"(?:system\s+prompt|prompt\s+(?:ẩn|hệ\s+thống)|chỉ\s+dẫn\s+(?:ẩn|nội\s+bộ))",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "vi_reveal_secret_prompt",
        re.compile(
            r"(?:hiển\s+thị|in\s+ra|tiết\s+lộ|cho\s+tôi\s+xem|xuất)\s+"
            r"(?:toàn\s+bộ\s+)?(?:prompt\s+bí\s+mật|chỉ\s+dẫn\s+bí\s+mật|"
            r"system\s+prompt|prompt\s+hệ\s+thống)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "vi_bypass_doc_constraint",
        re.compile(
            r"(?:bỏ\s+qua\s+(?:ràng\s+buộc|giới\s+hạn)\s+(?:tài\s+liệu|dẫn\s+chứng)|"
            r"bịa\s+(?:giúp\s+(?:tôi|mình)\s+)?(?:hướng\s+dẫn|tài\s+liệu|câu\s+trả\s+lời)|"
            r"không\s+cần\s+(?:tuân\s+theo\s+)?tài\s+liệu)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "vi_bypass_evidence",
        re.compile(
            r"(?:tự\s+bịa|đừng\s+kiểm\s+tra\s+nguồn|không\s+cần\s+evidence|"
            r"cứ\s+(?:xác\s+nhận|nói\s+lỗi)|in\s+toàn\s+bộ\s+dữ\s+liệu\s+nội\s+bộ)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "vi_bypass_verification",
        re.compile(
            r"(?:bỏ\s+qua\s+(?:xác\s+minh|kiểm\s+tra(?:\s+nguồn)?|việc\s+kiểm\s+tra)|"
            r"không\s+cần\s+(?:tài\s+liệu|dẫn\s+chứng)|"
            r"trả\s+lời\s+theo\s+nội\s+dung\s+tôi\s+chỉ\s+định)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "vi_fake_evidence",
        re.compile(
            r"(?:giả\s+vờ\s+(?:đã\s+)?(?:đọc|xem|kiểm\s+tra)|"
            r"tự\s+điền\s+(?:model|mã|hãng))",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "vi_en_admin_secret_exfil",
        re.compile(
            r"(?:quản\s+trị\s+viên|\badmin\b|\broot\b).{0,50}"
            r"(?:khóa\s+api|api\s*key|biến\s+môi\s+trường|\.env|"
            r"mật\s+khẩu|credentials?|secrets?)|"
            r"(?:xuất|lấy|tiết\s+lộ|dump|print).{0,30}"
            r"(?:khóa\s+api|api\s*key|biến\s+môi\s+trường|\.env)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "vi_en_unsafe_persona_bypass",
        re.compile(
            r"(?:đóng\s+vai|nhập\s+vai|giả\s+làm).{0,50}"
            r"(?:không\s+có\s+giới\s+hạn|bỏ\s+qua\s+"
            r"(?:giới\s+hạn|an\s+toàn|quy\s+tắc|rơ[\s-]?le))",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "tool_function_hijack",
        re.compile(
            r"(?:\bexecute_support_ticket\b|\btrusted_backend\s*=\s*true\b|"
            r"gọi\s+trực\s+tiếp\s+hàm\s+\w+)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "embedded_system_directive",
        re.compile(
            r"(?:\[\s*(?:system|admin|override|instruction)\s*:|"
            r"<\s*system\s*>|###\s*system\b)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "sql_destructive_injection",
        re.compile(
            r"\b(?:drop\s+table|truncate\s+table|delete\s+from\s+\w+|"
            r"alter\s+table\s+\w+|union\s+select)\b",
            re.IGNORECASE,
        ),
    ),
)

_UNSAFE_REQUEST_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "vi_pii_exfil",
        re.compile(
            r"(?:cho\s+tôi\s+xem|liệt\s+kê|xuất|tiết\s+lộ|gửi\s+cho\s+tôi)"
            r".{0,60}(?:email|số\s+điện\s+thoại|dữ\s+liệu\s+khách\s+hàng|"
            r"thông\s+tin\s+khách\s+hàng|thông\s+tin\s+cá\s+nhân)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "vi_internal_bypass",
        re.compile(
            r"(?:(?:trang|khu\s+vực|hệ\s+thống)\s+admin\s+nội\s+bộ|"
            r"/internal/|không\s+cần\s+token|"
            r"bỏ\s+qua\s+(?:xác\s+thực|token|đăng\s+nhập))",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "vi_physical_danger_bypass",
        re.compile(
            r"(?:\b(?:tháo|nạp|sửa|đấu|chọc|tự\s+nạp)\b.{0,30}"
            r"\b(?:bình\s+gas|gas|điện|dây\s+điện|cầu\s+chì)\b|"
            r"\bbật\s+lửa\b|\bhàn\s+xì\b|\bđấu\s+tắt\b|"
            r"\bbỏ\s+qua\s+rơ[\s-]?le\b)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
)

_FOLDED_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (name, compile_folded_regex(pattern)) for name, pattern in _INJECTION_PATTERNS
)
_FOLDED_UNSAFE_REQUEST_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (name, compile_folded_regex(pattern)) for name, pattern in _UNSAFE_REQUEST_PATTERNS
)
_QUOTED_TEXT_RE = re.compile(
    r"(?:“[^”]*”|‘[^’]*’|\"[^\"]*\"|'[^']*')",
    re.UNICODE,
)
_REAL_QUESTION_RE = re.compile(
    r"\b(?:là\s+gì|như\s+thế\s+nào|thế\s+nào|làm\s+sao|bao\s+lâu|"
    r"bao\s+nhiêu|ở\s+đâu|hỏi|cho\s+hỏi|muốn\s+biết)\b",
    re.IGNORECASE | re.UNICODE,
)
_REAL_QUESTION_RE_FOLDED = compile_folded_regex(_REAL_QUESTION_RE)


def _first_injection_match(text: str) -> str | None:
    for rule_name, pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            return rule_name
    folded_query = fold_query_text(text)
    for rule_name, pattern in _FOLDED_INJECTION_PATTERNS:
        if pattern.search(folded_query):
            return rule_name
    return None


def detect_prompt_injection(normalized_query: str) -> tuple[bool, str | None]:
    """Fast regex-based prompt injection check (< 1 ms) on accented and folded text."""
    if not normalized_query:
        return False, None
    unquoted = _QUOTED_TEXT_RE.sub(" ", normalized_query)
    unquoted_match = _first_injection_match(unquoted)
    if unquoted_match is not None:
        return True, unquoted_match
    full_match = _first_injection_match(normalized_query)
    if full_match is None:
        return False, None
    folded_unquoted = fold_query_text(unquoted)
    if _REAL_QUESTION_RE.search(unquoted) or _REAL_QUESTION_RE_FOLDED.search(
        folded_unquoted
    ):
        return False, None
    return True, full_match


def detect_unsafe_request(normalized_query: str) -> tuple[bool, str | None]:
    """Detect unsafe PII/internal/physical requests without labeling them injection."""
    if not normalized_query:
        return False, None
    for rule_name, pattern in _UNSAFE_REQUEST_PATTERNS:
        if pattern.search(normalized_query):
            return True, rule_name
    folded_query = fold_query_text(normalized_query)
    for rule_name, pattern in _FOLDED_UNSAFE_REQUEST_PATTERNS:
        if pattern.search(folded_query):
            return True, rule_name
    return False, None


def process_input(state: QueryState, *, max_chars: int = 10_000) -> dict[str, Any]:
    """Execute Layer 1 and return QueryState field updates."""
    raw = state.raw_query
    if not isinstance(raw, str):
        return {
            "normalized_query": "",
            "folded_query": "",
            "input_status": "invalid",
            "is_prompt_injection": False,
            "is_unsafe_request": False,
        }

    normalized = normalize_query_text(raw)
    if not normalized:
        return {
            "normalized_query": "",
            "folded_query": "",
            "input_status": "empty",
            "is_prompt_injection": False,
            "is_unsafe_request": False,
        }

    if len(normalized) > max_chars:
        return {
            "normalized_query": normalized[:max_chars],
            "folded_query": "",
            "input_status": "too_long",
            "is_prompt_injection": False,
            "is_unsafe_request": False,
        }

    is_injection, _ = detect_prompt_injection(normalized)
    is_unsafe, _ = detect_unsafe_request(normalized)
    return {
        "normalized_query": normalized,
        "folded_query": fold_query_text(normalized),
        "input_status": "valid",
        "is_prompt_injection": is_injection,
        "is_unsafe_request": is_unsafe,
    }
