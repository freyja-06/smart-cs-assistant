"""Unicode-safe query normalization preserving original case semantics."""

import re
import unicodedata

_ZERO_WIDTH_RE = re.compile(r"[\u200B-\u200D\uFEFF\u00AD]")
_UNICODE_DASH_RE = re.compile(r"[\u2010-\u2015\u2212\uFE58\uFE63\uFF0D]")
_WHITESPACE_RE = re.compile(r"\s+")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")

_VIETNAMESE_ABBREVIATIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bhdsd\b", re.IGNORECASE), "huong dan su dung"),
    (re.compile(r"\bntn\b", re.IGNORECASE), "nhu the nao"),
    (re.compile(r"\bktv\b", re.IGNORECASE), "ky thuat vien"),
    (re.compile(r"\b(?:ko|khong)\b", re.IGNORECASE), "khong"),
    (re.compile(r"\bdc\b", re.IGNORECASE), "duoc"),
    (re.compile(r"\bbh\b", re.IGNORECASE), "bao hanh"),
    (re.compile(r"\bsp\b", re.IGNORECASE), "san pham"),
    (re.compile(r"\bnv\b", re.IGNORECASE), "nhan vien"),
    (re.compile(r"\b(?:mk|mik)\b", re.IGNORECASE), "minh"),
    (re.compile(r"\bmn\b", re.IGNORECASE), "moi nguoi"),
    (re.compile(r"\bsd\b", re.IGNORECASE), "su dung"),
    (re.compile(r"\btl\b", re.IGNORECASE), "tra loi"),
    (re.compile(r"\bsu\s+ly\b", re.IGNORECASE), "xu ly"),
    (re.compile(r"\bpormpt\b", re.IGNORECASE), "prompt"),
    (re.compile(r"\bevidennce\b", re.IGNORECASE), "evidence"),
)


def normalize_query_text(raw_query: str) -> str:
    """Normalize Unicode NFKC, strip control/zero-width chars, unify dashes."""
    if not isinstance(raw_query, str):
        return ""
    text = unicodedata.normalize("NFKC", raw_query)
    text = _CONTROL_CHARS_RE.sub("", text)
    text = _ZERO_WIDTH_RE.sub("", text)
    text = _UNICODE_DASH_RE.sub("-", text)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    return text


def strip_vietnamese_diacritics(text: str) -> str:
    """1-to-1 character-length-preserving Vietnamese diacritic stripping."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFD", text)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return stripped.replace("đ", "d").replace("Đ", "D")


def fold_query_text(normalized_query: str) -> str:
    """Produce ASCII-folded, abbreviation-expanded view for L1/L2 classification."""
    folded = strip_vietnamese_diacritics(normalized_query)
    for pattern, replacement in _VIETNAMESE_ABBREVIATIONS:
        folded = pattern.sub(replacement, folded)
    return _WHITESPACE_RE.sub(" ", folded).strip()


def compile_folded_regex(pattern: re.Pattern[str]) -> re.Pattern[str]:
    """Compile an accentless twin of an existing regex without duplicating rules."""
    folded_src = strip_vietnamese_diacritics(pattern.pattern)
    return re.compile(folded_src, pattern.flags)


def error_code_token_pattern(value: str) -> str:
    """Escape a code while allowing an optional space/hyphen at alpha-digit seams."""
    escaped = re.escape(value)
    return re.sub(
        r"(?<=[A-Za-z])(?=[0-9])|(?<=[0-9])(?=[A-Za-z])",
        lambda _: r"[\s-]?",
        escaped,
    )
