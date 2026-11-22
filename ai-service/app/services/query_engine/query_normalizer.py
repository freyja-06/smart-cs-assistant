"""Unicode-safe query normalization preserving original case semantics."""

import re
import unicodedata

_ZERO_WIDTH_RE = re.compile(r"[\u200B-\u200D\uFEFF\u00AD]")
_UNICODE_DASH_RE = re.compile(r"[\u2010-\u2015\u2212\uFE58\uFE63\uFF0D]")
_WHITESPACE_RE = re.compile(r"\s+")


def normalize_query_text(raw_query: str) -> str:
    """Normalize Unicode NFC, strip zero-width chars, unify dashes and whitespace."""
    if not isinstance(raw_query, str):
        return ""
    text = unicodedata.normalize("NFC", raw_query)
    text = _ZERO_WIDTH_RE.sub("", text)
    text = _UNICODE_DASH_RE.sub("-", text)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    return text
