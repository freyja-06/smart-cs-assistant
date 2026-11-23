"""Layer 2B: collision-safe extraction of brands, models, error codes, doc types."""

import re

from app.services.entity_resolution.alias_matcher import (
    DEFAULT_BRAND_ALIASES,
    is_all_brands_query,
)
from pydantic import BaseModel, Field

FEATURE_BLOCKLIST: frozenset[str] = frozenset(
    {
        "iauto-x",
        "nanoe-x",
        "nanoe-g",
        "wi-fi",
        "e-ion",
        "eco-navi",
        "rapid-air",
        "smart-inverter",
        "turbo-drum",
    }
)

_COMMON_LOWER_STOPWORDS: frozenset[str] = frozenset(
    {
        "de",
        "la",
        "gi",
        "co",
        "bi",
        "va",
        "or",
        "in",
        "on",
        "at",
        "to",
        "of",
        "no",
        "do",
        "se",
        "so",
        "ve",
        "tu",
        "ra",
        "ma",
        "lo",
        "ko",
    }
)

_QUOTED_EXAMPLE_RE = re.compile(
    r"(?:“[^”]*”|‘[^’]*’|\"[^\"]*\"|'[^']*')",
    re.UNICODE,
)
_HYPOTHETICAL_EXAMPLE_RE = re.compile(
    r"[^,.;!?]{0,35}\b(?:chỉ\s+là\s+ví\s+dụ|trong\s+(?:câu\s+)?ví\s+dụ|"
    r"đoạn\s+tôi\s+trích)\b[^,.;!?]{0,35}",
    re.IGNORECASE | re.UNICODE,
)
_BRAND_CAPTURE_STOPWORDS: frozenset[str] = frozenset(
    {
        "và",
        "hoặc",
        "hay",
        "nào",
        "gì",
        "đó",
        "này",
        "kia",
        "của",
        "là",
        "có",
        "không",
        "khác",
        "nên",
        "từ",
        "như",
        "với",
        "để",
    }
)
_NEGATED_SEGMENT_RE = re.compile(
    r"(?:không\s+phải|đừng\s+tra(?:\s+mã\s+lỗi)?|không\s+báo\s+lỗi|"
    r"không\s+dùng|chứ\s+không\s+phải)\s+[^,.;!?]{1,45}",
    re.IGNORECASE | re.UNICODE,
)

_ERROR_ANCHOR_RE = re.compile(
    r"(?:mã(?:\s+(?:lỗi|sự\s+cố))?|báo(?:\s+lỗi)?|"
    r"hiển\s+thị(?:\s+(?:mã\s+)?lỗi)?|hiện(?:\s+(?:mã\s+)?lỗi)?|"
    r"nhấp\s+nháy|nháy|nhay|cảnh\s+báo|lỗi|error\s+code|error|"
    r"tra\s+cứu(?:\s+ý\s+nghĩa)?(?:\s+của)?|ý\s+nghĩa\s+của|"
    r"liên\s+quan\s+đến)\s*[:\"'“”()]*\s*"
    r"([A-Za-z]{1,3}[A-Za-z0-9]{0,3}(?:(?:\s*(?:,|/|và|hoặc|hay|and|or)\s*)"
    r"[A-Za-z]{1,3}[A-Za-z0-9]{0,3})*)",
    re.IGNORECASE | re.UNICODE,
)
_SINGLE_ERROR_TOKEN_RE = re.compile(r"\b([A-Za-z]{1,3}[A-Za-z0-9]{0,3})\b")
_MODEL_CANDIDATE_RE = re.compile(
    r"\b([A-Za-z0-9]{2,}(?:[-/][A-Za-z0-9]+)+|"
    r"[A-Za-z]{1,4}\d{3,}[A-Za-z0-9]*|"
    r"[A-Za-z]{2,4}\d{2,}[A-Za-z0-9]*|\d+[A-Za-z]{2,}[A-Za-z0-9]*)\b"
)
_EXPLICIT_BRAND_PATTERN_RE = re.compile(
    r"(?:\b(?:hãng|thương\s+hiệu)\s+([A-Za-z][\w.-]{1,24}))",
    re.IGNORECASE | re.UNICODE,
)
_DOC_TYPE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "warranty_policy",
        re.compile(
            r"\b(?:bảo\s+hành|đổi\s+trả|đổi\s+mới|hoàn\s+tiền|phí\s+trả|warranty)\b",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "safety",
        re.compile(
            r"\b(?:an\s+toàn|cảnh\s+báo|rò\s+rỉ|giật\s+điện|cháy\s+nổ|safety)\b",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "dimensions",
        re.compile(
            r"\b(?:kích\s+thước|trọng\s+lượng|chiều\s+cao|chiều\s+rộng|dimensions)\b",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "manual",
        re.compile(
            r"\b(?:hướng\s+dẫn|sử\s+dụng|vệ\s+sinh|chế\s+độ|cài\s+đặt|manual|guide)\b",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
)
_KNOWN_BRAND_TOKENS: frozenset[str] = frozenset(
    set(DEFAULT_BRAND_ALIASES.keys())
    | {
        "daikin",
        "toshiba",
        "sharp",
        "electrolux",
        "aqua",
        "sony",
        "bosch",
        "midea",
        "casper",
        "panasonik",
        "samsumg",
    }
)


class ExtractedEntities(BaseModel):
    brands: list[str] = Field(default_factory=list)
    models: list[str] = Field(default_factory=list)
    error_codes: list[str] = Field(default_factory=list)
    doc_types: list[str] = Field(default_factory=list)
    all_brands_requested: bool = False


def _is_valid_error_token(token: str) -> bool:
    if not token or len(token) > 5:
        return False
    has_digit = any(ch.isdigit() for ch in token)
    has_upper = any(ch.isupper() for ch in token)
    if has_digit:
        return True
    if token.casefold() in _COMMON_LOWER_STOPWORDS and not has_upper:
        return False
    return has_upper and len(token) <= 3


def _overlaps(span: tuple[int, int], blocked: list[tuple[int, int]]) -> bool:
    start, end = span
    return any(not (end <= b_start or start >= b_end) for b_start, b_end in blocked)


def extract_entities(  # noqa: C901
    raw_query: str,
    normalized_query: str,
    *,
    explicit_product_model: str | None = None,
) -> ExtractedEntities:  # noqa: C901
    """Two-pass extractor: anchored error codes first, then non-overlapping models."""
    text = normalized_query or raw_query
    active_text = _QUOTED_EXAMPLE_RE.sub(" ", text)
    active_text = _HYPOTHETICAL_EXAMPLE_RE.sub(" ", active_text)
    active_text = _NEGATED_SEGMENT_RE.sub(" ", active_text)
    error_codes: list[str] = []
    blocked_spans: list[tuple[int, int]] = []

    for anchor_match in _ERROR_ANCHOR_RE.finditer(active_text):
        group_text = anchor_match.group(1)
        group_start = anchor_match.start(1)
        for token_match in _SINGLE_ERROR_TOKEN_RE.finditer(group_text):
            token = token_match.group(1)
            if _is_valid_error_token(token):
                if token not in error_codes:
                    error_codes.append(token)
                abs_start = group_start + token_match.start(1)
                abs_end = group_start + token_match.end(1)
                blocked_spans.append((abs_start, abs_end))

    models: list[str] = []
    if explicit_product_model and explicit_product_model.strip():
        models.append(explicit_product_model.strip())

    for match in _MODEL_CANDIDATE_RE.finditer(active_text):
        candidate = match.group(1)
        if _overlaps(match.span(1), blocked_spans):
            continue
        lowered = candidate.casefold()
        if lowered in FEATURE_BLOCKLIST:
            continue
        if not any(ch.isdigit() for ch in candidate):
            continue
        if len(candidate) < 4 and "-" not in candidate and "/" not in candidate:
            continue
        if candidate.isdigit():
            continue
        if re.fullmatch(r"\d+[a-zA-Z]{1,2}", candidate):
            continue
        if candidate not in models:
            models.append(candidate)

    brands: list[str] = []
    seen_brand_cf: set[str] = set()
    for token in re.findall(r"[^\W_]+", active_text, flags=re.UNICODE):
        cf = token.casefold()
        if cf in _KNOWN_BRAND_TOKENS and cf not in seen_brand_cf:
            seen_brand_cf.add(cf)
            brands.append(token)

    for match in _EXPLICIT_BRAND_PATTERN_RE.finditer(active_text):
        raw_brand = match.group(1).strip()
        cf = raw_brand.casefold()
        if (
            cf
            and len(cf) >= 2
            and cf not in _BRAND_CAPTURE_STOPWORDS
            and cf not in seen_brand_cf
        ):
            seen_brand_cf.add(cf)
            brands.append(raw_brand)

    doc_types: list[str] = []
    for doc_type, pattern in _DOC_TYPE_PATTERNS:
        if pattern.search(text) and doc_type not in doc_types:
            doc_types.append(doc_type)

    return ExtractedEntities(
        brands=brands,
        models=models,
        error_codes=error_codes,
        doc_types=doc_types,
        all_brands_requested=is_all_brands_query(text),
    )
