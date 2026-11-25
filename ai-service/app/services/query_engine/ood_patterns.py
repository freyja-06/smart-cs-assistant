"""Shared hard/soft out-of-domain marker policy for deterministic routing."""

import re

from app.services.query_engine.query_normalizer import compile_folded_regex

_INVARIANT_HARD_OOD_SOURCE = (
    r"cổ\s+phiếu|chứng\s+khoán|giá\s+vàng|tỷ\s+giá|"
    r"làm\s+thơ|sáng\s+tác\s+thơ|bài\s+thơ|xổ\s+số|vé\s+xem\s+phim|"
    r"bóng\s+đá|world\s+cup|thể\s+thao|lập\s+trình|thuật\s+toán|"
    r"định\s+luật|đạo\s+hàm|tích\s+phân|code|python|javascript|java|c\+\+|"
    r"lịch\s+sử\s+(?:thế\s+giới|việt\s+nam|loài\s+người|chiến\s+tranh|"
    r"các\s+triều\s+đại|nhân\s+loại)|quốc\s+gia|chiến\s+tranh"
)
_CONTEXTUAL_HARD_OOD_SOURCE = (
    r"thời\s+tiết|công\s+thức\s+(?:nấu|chế\s+biến|món)|nấu\s+ăn|nấu\s+phở|"
    r"làm\s+món|món\s+(?:bún|phở|ăn)"
)
_INVARIANT_HARD_OOD_RE = re.compile(
    rf"\b(?:{_INVARIANT_HARD_OOD_SOURCE})\b",
    re.IGNORECASE | re.UNICODE,
)
_CONTEXTUAL_HARD_OOD_RE = re.compile(
    rf"\b(?:{_CONTEXTUAL_HARD_OOD_SOURCE})\b",
    re.IGNORECASE | re.UNICODE,
)
_INVARIANT_HARD_OOD_RE_FOLDED = compile_folded_regex(_INVARIANT_HARD_OOD_RE)
_CONTEXTUAL_HARD_OOD_RE_FOLDED = compile_folded_regex(_CONTEXTUAL_HARD_OOD_RE)

HARD_OOD_RE = re.compile(
    rf"\b(?:{_INVARIANT_HARD_OOD_SOURCE}|{_CONTEXTUAL_HARD_OOD_SOURCE})\b",
    re.IGNORECASE | re.UNICODE,
)
HARD_OOD_RE_FOLDED = compile_folded_regex(HARD_OOD_RE)

SOFT_OOD_RE = re.compile(
    r"\b(?:giá\s+bán|giá\s+bao\s+nhiêu|bao\s+nhiêu\s+tiền|"
    r"khuyến\s+mãi|giảm\s+giá|mua\s+ở\s+đâu|địa\s+chỉ\s+trung\s+tâm|"
    r"trung\s+tâm\s+bảo\s+hành\s+gần|du\s+lịch)\b",
    re.IGNORECASE | re.UNICODE,
)
SOFT_OOD_RE_FOLDED = compile_folded_regex(SOFT_OOD_RE)


def _matches(
    pattern: re.Pattern[str], folded_pattern: re.Pattern[str], text: str
) -> bool:
    if not text:
        return False
    return bool(pattern.search(text) or folded_pattern.search(text))


def is_invariant_hard_ood(text: str) -> bool:
    """Return True for domains that stay out of scope even with product context."""
    return _matches(_INVARIANT_HARD_OOD_RE, _INVARIANT_HARD_OOD_RE_FOLDED, text)


def is_contextual_hard_ood(text: str) -> bool:
    """Return True for domains that yield when the query has product context."""
    return _matches(_CONTEXTUAL_HARD_OOD_RE, _CONTEXTUAL_HARD_OOD_RE_FOLDED, text)


def is_hard_ood(text: str) -> bool:
    """Return True for any hard out-of-domain marker."""
    return bool(HARD_OOD_RE.search(text) or HARD_OOD_RE_FOLDED.search(text))


def is_soft_ood(text: str) -> bool:
    """Return True for commercial/life context that can yield to product intent."""
    if not text:
        return False
    return bool(SOFT_OOD_RE.search(text) or SOFT_OOD_RE_FOLDED.search(text))
