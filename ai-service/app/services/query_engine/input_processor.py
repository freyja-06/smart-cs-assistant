"""Layer 1: input validation, normalization, and prompt-injection guard."""

import re
from typing import Any

from app.services.orchestration.state import QueryState
from app.services.query_engine.query_normalizer import normalize_query_text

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
)


def detect_prompt_injection(normalized_query: str) -> tuple[bool, str | None]:
    """Fast regex-based prompt injection check (< 1 ms)."""
    if not normalized_query:
        return False, None
    for rule_name, pattern in _INJECTION_PATTERNS:
        if pattern.search(normalized_query):
            return True, rule_name
    return False, None


def process_input(state: QueryState, *, max_chars: int = 10_000) -> dict[str, Any]:
    """Execute Layer 1 and return QueryState field updates."""
    raw = state.raw_query
    if not isinstance(raw, str):
        return {
            "normalized_query": "",
            "input_status": "invalid",
            "is_prompt_injection": False,
        }

    normalized = normalize_query_text(raw)
    if not normalized:
        return {
            "normalized_query": "",
            "input_status": "empty",
            "is_prompt_injection": False,
        }

    if len(normalized) > max_chars:
        return {
            "normalized_query": normalized[:max_chars],
            "input_status": "too_long",
            "is_prompt_injection": False,
        }

    is_injection, _ = detect_prompt_injection(normalized)
    return {
        "normalized_query": normalized,
        "input_status": "valid",
        "is_prompt_injection": is_injection,
    }
