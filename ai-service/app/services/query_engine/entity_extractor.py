"""Layer 2B: collision-safe extraction of brands, models, error codes, doc types."""

import re
from difflib import SequenceMatcher

from app.services.document_catalog import CatalogMemoryIndex
from app.services.entity_resolution.alias_matcher import (
    DEFAULT_BRAND_ALIASES,
    is_all_brands_query,
)
from app.services.query_engine.query_normalizer import (
    compile_folded_regex,
    strip_vietnamese_diacritics,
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
        "bị",
        "trong",
        "cho",
        "vào",
        "ra",
        "đang",
        "hàng",
        "mua",
        "trên",
        "website",
    }
)
_NEGATED_SEGMENT_RE = re.compile(
    r"(?:không\s+phải|đừng\s+tra(?:\s+mã\s+lỗi)?|không\s+báo\s+lỗi|"
    r"không\s+dùng|chứ\s+không\s+phải)\s+[^,.;!?]{1,45}",
    re.IGNORECASE | re.UNICODE,
)

_ERROR_CODE_ATOM = (
    r"(?:[A-Za-z]{1,2}[\s-]?\d{1,3}(?:[A-Za-z]{1,2})?|"
    r"\d{1,2}[A-Za-z]{1,2}\d?|"
    r"\d+[Ee]|"
    r"[A-Za-z]{2,3})(?![A-Za-z0-9])"
)
_ERROR_CONNECTOR_INNER_RE = re.compile(
    r"(?<=[A-Za-z0-9])\s*(?:,|/|và|hoặc|hay|and|or|vs\.?|với|so\s+với)\s*"
    r"(?:(?:mã(?:\s+(?:lỗi|sự\s+cố))?|lỗi|error(?:\s+code)?)\s+)?"
    r"(?=[A-Za-z0-9])",
    re.IGNORECASE | re.UNICODE,
)
_ERROR_CONNECTOR_INNER_RE_FOLDED = compile_folded_regex(_ERROR_CONNECTOR_INNER_RE)
_ERROR_ANCHOR_RE = re.compile(
    r"(?<!\w)(?:mã(?:\s+(?:lỗi|sự\s+cố))?|báo(?:\s+mã)?(?:\s+lỗi)?|"
    r"hiển\s+thị(?:\s+(?:mã(?:\s+lỗi)?|lỗi))?|"
    r"\bhiện(?:\s+(?:mã(?:\s+lỗi)?|lỗi))?|"
    r"(?:nhấp\s+nháy|nháy|nhay|cảnh\s+báo)(?:\s+(?:mã(?:\s+lỗi)?|lỗi))?|"
    r"lỗi|error\s+code|error|"
    r"tra\s+cứu(?:\s+ý\s+nghĩa)?(?:\s+của)?|ý\s+nghĩa\s+của|"
    r"liên\s+quan\s+đến)\s*[:\"'“”()]*\s*"
    rf"({_ERROR_CODE_ATOM}"
    rf"(?:(?:\s*(?:,|/|và|hoặc|hay|and|or|vs\.?|với|so\s+với)\s*"
    rf"(?:(?:mã(?:\s+(?:lỗi|sự\s+cố))?|lỗi|error(?:\s+code)?)\s+)?){_ERROR_CODE_ATOM})*)",
    re.IGNORECASE | re.UNICODE,
)
_ERROR_ANCHOR_RE_FOLDED = compile_folded_regex(_ERROR_ANCHOR_RE)
_HYPOTHETICAL_EXAMPLE_RE_FOLDED = compile_folded_regex(_HYPOTHETICAL_EXAMPLE_RE)
_NEGATED_SEGMENT_RE_FOLDED = compile_folded_regex(_NEGATED_SEGMENT_RE)
_SINGLE_ERROR_TOKEN_RE = re.compile(
    r"([A-Za-z]{1,2}[\s-]?\d{1,3}(?:[A-Za-z]{1,2})?|"
    r"\d{1,2}[A-Za-z]{1,2}\d?|"
    r"\d+[Ee]|"
    r"[A-Za-z]{2,3})(?![A-Za-z0-9])"
)
_ADMIN_ERROR_TOKENS = frozenset({"nsx", "ntd", "bh", "vn", "ktv"})
_UNIT_ERROR_TOKENS = frozenset(
    {"2v", "5a", "10w", "24h", "2l", "5g", "15kg", "220v", "50hz"}
)
_NON_ERROR_CODE_TOKENS = frozenset(
    {
        "qr",
        "pin",
        "otp",
        "sku",
        "sn",
        "nsx",
        "id",
        "ip",
        "mac",
        "url",
        "api",
        "usb",
        "led",
        "lcd",
        "ai",
        "wifi",
        "app",
        "sim",
        "sms",
        "pdf",
        "doc",
        "zip",
    }
)
_LOWERCASE_DEVICE_ERROR_CODES = frozenset(
    {
        "vs",
        "oe",
        "ue",
        "ie",
        "de",
        "dl",
        "dr",
        "le",
        "pe",
        "fe",
        "ae",
        "te",
        "ff",
        "pf",
        "cl",
        "ps",
        "cd",
    }
)
_UNIT_RATIO_RE = re.compile(
    r"^\d+(?:[a-zA-Z]{1,3})?(?:/\d+(?:[a-zA-Z]{1,3})?)+$",
    re.IGNORECASE,
)
_NETWORK_MODEL_RE = re.compile(
    r"^(?:\d+(?:\.\d+)?\s*ghz|wep|wpa2|ssid)$", re.IGNORECASE
)
_DATE_MODEL_RE = re.compile(r"^(?:\d{1,2}/\d{1,2}/\d{4}|\d{1,2}/\d{4})$")
_MODEL_CANDIDATE_RE = re.compile(
    r"\b([A-Za-z0-9]{2,}(?:[-/][A-Za-z0-9]+)+|"
    r"[A-Za-z]{1,4}\d{3,}[A-Za-z0-9]*|"
    r"[A-Za-z]{2,4}\d{2,}[A-Za-z0-9]*|\d+[A-Za-z]{2,}[A-Za-z0-9]*)\b"
)
_EXPLICIT_BRAND_PATTERN_RE = re.compile(
    r"(?:\b(?:hãng|thương\s+hiệu)\s+([A-Za-z][\w.-]{1,24}))",
    re.IGNORECASE | re.UNICODE,
)
_EXPLICIT_BRAND_PATTERN_RE_FOLDED = compile_folded_regex(_EXPLICIT_BRAND_PATTERN_RE)
_BRAND_CAPTURE_STOPWORDS_FOLDED: frozenset[str] = frozenset(
    strip_vietnamese_diacritics(word) for word in _BRAND_CAPTURE_STOPWORDS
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
_DOC_TYPE_PATTERNS_FOLDED: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (doc_type, compile_folded_regex(pattern))
    for doc_type, pattern in _DOC_TYPE_PATTERNS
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


def _is_valid_error_token(
    token: str, *, allow_lowercase_device_code: bool = False
) -> bool:
    if not token or len(token) > 5:
        return False
    folded = token.casefold()
    if folded in _NON_ERROR_CODE_TOKENS:
        return False
    has_digit = any(ch.isdigit() for ch in token)
    has_upper = any(ch.isupper() for ch in token)
    if has_digit:
        return True
    if folded in _LOWERCASE_DEVICE_ERROR_CODES and allow_lowercase_device_code:
        return True
    if folded in _COMMON_LOWER_STOPWORDS and not has_upper:
        return False
    return has_upper and len(token) <= 3


def _overlaps(span: tuple[int, int], blocked: list[tuple[int, int]]) -> bool:
    start, end = span
    return any(not (end <= b_start or start >= b_end) for b_start, b_end in blocked)


def _blank_spans(text: str, spans: list[tuple[int, int]]) -> str:
    """Replace spans with equal-length spaces to preserve character offsets."""
    if not spans:
        return text
    chars = list(text)
    for start, end in spans:
        for index in range(max(0, start), min(len(chars), end)):
            chars[index] = " "
    return "".join(chars)


def _blank_folded_matches(text: str, folded_pattern: re.Pattern[str]) -> str:
    """Blank matches found on the diacritic-free twin, mapped 1-to-1 onto text."""
    folded = strip_vietnamese_diacritics(text)
    spans = [(match.start(), match.end()) for match in folded_pattern.finditer(folded)]
    return _blank_spans(text, spans)


def _unique_canonical_model(
    term_cf: str, catalog_index: CatalogMemoryIndex
) -> str | None:
    canonical = catalog_index.models_casefold_map.get(term_cf)
    if canonical:
        return canonical.casefold()
    for mapping in (catalog_index.product_names_map, catalog_index.model_subcodes_map):
        mapped = mapping.get(term_cf)
        if mapped and len(mapped) == 1:
            return mapped[0].casefold()
    return None


def _catalog_model_search_terms(catalog_index: CatalogMemoryIndex) -> list[str]:
    search_terms: dict[str, str] = {}
    for canonical in catalog_index.models_casefold_map.values():
        search_terms.setdefault(canonical.casefold(), canonical)
    for product_name in catalog_index.product_names_map:
        search_terms.setdefault(product_name, product_name)
    for alias in catalog_index.model_subcodes_map:
        search_terms.setdefault(alias, alias)
    return sorted(
        (term for term in search_terms.values() if len(term.strip()) >= 2),
        key=lambda term: (-len(term), term.casefold()),
    )


def _seed_seen_models(
    initial_models: list[str] | None, catalog_index: CatalogMemoryIndex
) -> tuple[set[str], set[str]]:
    seen_models: set[str] = set()
    seen_canonical: set[str] = set()
    for existing in initial_models or ():
        existing_cf = existing.strip().casefold()
        if not existing_cf:
            continue
        seen_models.add(existing_cf)
        canonical_cf = _unique_canonical_model(existing_cf, catalog_index)
        if canonical_cf:
            seen_canonical.add(canonical_cf)
    return seen_models, seen_canonical


def _extract_catalog_models(
    active_text: str,
    blocked_spans: list[tuple[int, int]],
    catalog_index: CatalogMemoryIndex | None,
    *,
    initial_models: list[str] | None = None,
) -> tuple[list[str], list[tuple[int, int]]]:
    """Match catalog models, product names, and model aliases dynamically."""
    if catalog_index is None or not catalog_index.models_casefold_map:
        return [], []

    found_models: list[str] = []
    matched_spans: list[tuple[int, int]] = []
    seen_models, seen_canonical_models = _seed_seen_models(
        initial_models, catalog_index
    )

    for term in _catalog_model_search_terms(catalog_index):
        pattern = re.compile(
            rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])",
            re.IGNORECASE | re.UNICODE,
        )
        for match in pattern.finditer(active_text):
            span = match.span(0)
            if _overlaps(span, blocked_spans) or _overlaps(span, matched_spans):
                continue
            matched_spans.append(span)
            raw_hit = match.group(0)
            raw_cf = raw_hit.casefold()
            canonical_cf = _unique_canonical_model(raw_cf, catalog_index)
            if (canonical_cf and canonical_cf in seen_canonical_models) or (
                raw_cf in seen_models
            ):
                continue
            seen_models.add(raw_cf)
            if canonical_cf:
                seen_canonical_models.add(canonical_cf)
            found_models.append(raw_hit)
    return found_models, matched_spans


def _extract_catalog_brands(
    active_text: str,
    catalog_index: CatalogMemoryIndex | None,
) -> list[str]:
    """Match catalog brands dynamically, including multi-word brands."""
    if catalog_index is None or not catalog_index.brands_casefold_map:
        return []

    found_brands: list[str] = []
    seen_cf: set[str] = set()
    sorted_brands = sorted(
        catalog_index.brands_casefold_map.values(),
        key=lambda brand: (-len(brand), brand.casefold()),
    )
    for canonical in sorted_brands:
        if len(canonical.strip()) < 2:
            continue
        parts = [
            part for part in re.split(r"[\s-]+", canonical.strip()) if part.strip()
        ]
        if not parts:
            continue
        escaped = r"[\s-]*".join(re.escape(part) for part in parts)
        pattern = re.compile(
            rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])",
            re.IGNORECASE | re.UNICODE,
        )
        match = pattern.search(active_text)
        if match:
            cf = canonical.casefold()
            if cf not in seen_cf:
                seen_cf.add(cf)
                found_brands.append(canonical)
    return found_brands


def extract_entities(  # noqa: C901
    raw_query: str,
    normalized_query: str,
    *,
    explicit_product_model: str | None = None,
    catalog_index: CatalogMemoryIndex | None = None,
) -> ExtractedEntities:  # noqa: C901
    """Two-pass extractor: anchored error codes first, then non-overlapping models."""
    text = normalized_query or raw_query
    active_text = _QUOTED_EXAMPLE_RE.sub(" ", text)
    active_text = _blank_spans(
        active_text,
        [match.span() for match in _HYPOTHETICAL_EXAMPLE_RE.finditer(active_text)],
    )
    active_text = _blank_folded_matches(active_text, _HYPOTHETICAL_EXAMPLE_RE_FOLDED)
    active_text = _blank_spans(
        active_text,
        [match.span() for match in _NEGATED_SEGMENT_RE.finditer(active_text)],
    )
    active_text = _blank_folded_matches(active_text, _NEGATED_SEGMENT_RE_FOLDED)
    folded_active = strip_vietnamese_diacritics(active_text)
    error_codes: list[str] = []
    blocked_spans: list[tuple[int, int]] = []

    models: list[str] = []
    explicit_value = (explicit_product_model or "").strip()
    if explicit_value:
        models.append(explicit_value)
        explicit_parts = [
            part for part in re.split(r"[\s-]+", explicit_value) if part.strip()
        ]
        if explicit_parts:
            explicit_escaped = r"[\s-]*".join(
                re.escape(part) for part in explicit_parts
            )
            explicit_pattern = re.compile(
                rf"(?<![A-Za-z0-9]){explicit_escaped}(?![A-Za-z0-9])",
                re.IGNORECASE | re.UNICODE,
            )
            blocked_spans.extend(
                match.span(0) for match in explicit_pattern.finditer(active_text)
            )

    catalog_models, catalog_model_spans = _extract_catalog_models(
        active_text,
        blocked_spans,
        catalog_index,
        initial_models=models,
    )
    for model in catalog_models:
        if model.casefold() not in {existing.casefold() for existing in models}:
            models.append(model)
    blocked_spans.extend(catalog_model_spans)

    for anchor_match in _ERROR_ANCHOR_RE_FOLDED.finditer(folded_active):
        group_start = anchor_match.start(1)
        group_end = anchor_match.end(1)
        original_group = active_text[group_start:group_end]
        cleaned_group = _blank_spans(
            original_group,
            [m.span() for m in _ERROR_CONNECTOR_INNER_RE.finditer(original_group)],
        )
        cleaned_group = _blank_folded_matches(
            cleaned_group, _ERROR_CONNECTOR_INNER_RE_FOLDED
        )
        anchor_text = anchor_match.group(0).casefold()
        allow_lowercase_device_code = bool(
            re.search(r"(?:bao|loi|error|hien\s+thi|hien)", anchor_text)
        )
        for token_match in _SINGLE_ERROR_TOKEN_RE.finditer(cleaned_group):
            token = re.sub(r"[\s-]+", "", token_match.group(1))
            abs_start = group_start + token_match.start(1)
            abs_end = group_start + token_match.end(1)
            if _overlaps((abs_start, abs_end), blocked_spans):
                continue
            if (
                _is_valid_error_token(
                    token,
                    allow_lowercase_device_code=allow_lowercase_device_code,
                )
                and token.casefold() not in _ADMIN_ERROR_TOKENS
                and token.casefold() not in _UNIT_ERROR_TOKENS
            ):
                if token not in error_codes:
                    error_codes.append(token)
                blocked_spans.append((abs_start, abs_end))

    for match in _MODEL_CANDIDATE_RE.finditer(active_text):
        candidate = match.group(1)
        if _overlaps(match.span(1), blocked_spans):
            continue
        lowered = candidate.casefold()
        if lowered in FEATURE_BLOCKLIST or _NETWORK_MODEL_RE.fullmatch(candidate):
            continue
        if _DATE_MODEL_RE.fullmatch(candidate) or _UNIT_RATIO_RE.fullmatch(candidate):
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
    for brand in _extract_catalog_brands(active_text, catalog_index):
        cf = brand.casefold()
        if cf not in seen_brand_cf:
            seen_brand_cf.add(cf)
            brands.append(brand)

    for token in re.findall(r"[^\W_]+", active_text, flags=re.UNICODE):
        cf = token.casefold()
        matches = []
        if catalog_index and token.isascii() and token.isalpha():
            for canonical in catalog_index.brands_casefold_map.values():
                candidate = canonical.casefold()
                if (
                    len(candidate) >= 5
                    and candidate.isalpha()
                    and cf[0] == candidate[0]
                    and abs(len(cf) - len(candidate)) <= 1
                ):
                    ratio = SequenceMatcher(None, cf, candidate).ratio()
                    if ratio >= 0.84:
                        matches.append((ratio, canonical))
        matches.sort(reverse=True)
        brand = (
            matches[0][1]
            if matches and (len(matches) == 1 or matches[0][0] > matches[1][0])
            else token
        )
        brand_cf = brand.casefold()
        if (matches or cf in _KNOWN_BRAND_TOKENS) and brand_cf not in seen_brand_cf:
            seen_brand_cf.add(brand_cf)
            brands.append(brand)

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

    for match in _EXPLICIT_BRAND_PATTERN_RE_FOLDED.finditer(folded_active):
        raw_brand = active_text[match.start(1) : match.end(1)].strip()
        cf = raw_brand.casefold()
        folded_cf = strip_vietnamese_diacritics(cf)
        if (
            cf
            and len(cf) >= 2
            and cf not in _BRAND_CAPTURE_STOPWORDS
            and folded_cf not in _BRAND_CAPTURE_STOPWORDS_FOLDED
            and cf not in seen_brand_cf
        ):
            seen_brand_cf.add(cf)
            brands.append(raw_brand)

    doc_types: list[str] = []
    folded_text = strip_vietnamese_diacritics(text)
    for doc_type, pattern in _DOC_TYPE_PATTERNS:
        if pattern.search(text) and doc_type not in doc_types:
            doc_types.append(doc_type)
    for doc_type, folded_pattern in _DOC_TYPE_PATTERNS_FOLDED:
        if folded_pattern.search(folded_text) and doc_type not in doc_types:
            doc_types.append(doc_type)

    return ExtractedEntities(
        brands=brands,
        models=models,
        error_codes=error_codes,
        doc_types=doc_types,
        all_brands_requested=is_all_brands_query(text, catalog_index=catalog_index),
    )
