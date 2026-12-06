"""Unicode-safe query normalization preserving original case semantics."""

import re
import unicodedata
from difflib import SequenceMatcher

try:
    from rapidfuzz import fuzz as _rf_fuzz
except ImportError:  # pragma: no cover
    _rf_fuzz = None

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


_PREPOSITIONAL_APPLIANCE_ENV_RE = re.compile(
    r"\b(?:bang|trong|vao|cho\s+vao|bo\s+vao|de(?:\s+trong|\s+vao)?)\s+"
    r"(?:may\s+rua\s+(?:bat|chen)|tu\s+lanh|tu\s+dong|lo\s+vi\s+song)\b",
    re.IGNORECASE,
)

_CATEGORY_ALIASES: dict[str, tuple[str, ...]] = {
    "fryer": ("noi chien khong dau", "noi chien", "airfryer", "air fryer"),
    "washing_machine": ("may giat",),
    "air_conditioner": ("dieu hoa", "may lanh", "dan lanh"),
    "network_device": (
        "router",
        "thiet bi mang",
        "bo phat wifi",
        "modem wifi",
        "cuc phat wifi",
    ),
    "refrigerator": ("tu lanh", "tu dong"),
    "television": ("smart tv", "android tv", "tivi", "ti vi", "tv"),
    "microwave": ("lo vi song",),
    "induction_cooker": ("bep dien tu", "bep hong ngoai", "bep tu"),
    "dishwasher": ("may rua bat", "may rua chen"),
    "water_purifier": ("may loc nuoc",),
    "vacuum": ("robot hut bui", "may hut bui"),
    "air_purifier": ("may loc khong khi",),
}

_ACCENTED_ONLY_CATEGORY_ALIASES: dict[str, tuple[str, ...]] = {
    "fryer": ("nồi",),
}

_FUZZY_BIGRAM_CATEGORY_ALIASES: tuple[tuple[str, str, str], ...] = (
    ("may", "may giat", "washing_machine"),
    ("may", "may lanh", "air_conditioner"),
    ("dieu", "dieu hoa", "air_conditioner"),
    ("dan", "dan lanh", "air_conditioner"),
    ("noi", "noi chien", "fryer"),
)
_FUZZY_BIGRAM_HOMOPHONE_STOPLIST: frozenset[tuple[str, str]] = frozenset(
    {
        ("may", "lan"),
        ("may", "lam"),
        ("may", "la"),
        ("noi", "chuyen"),
    }
)


def _pair_similarity(left: str, right: str) -> float:
    if _rf_fuzz is not None:
        return float(_rf_fuzz.ratio(left, right))
    return SequenceMatcher(None, left, right).ratio() * 100.0


def _fuzzy_bigram_category(folded: str) -> str | None:
    words = re.findall(r"[a-z0-9]+", folded)
    best_score = 0.0
    best_category: str | None = None
    for idx in range(len(words) - 1):
        w1, w2 = words[idx], words[idx + 1]
        if (w1, w2) in _FUZZY_BIGRAM_HOMOPHONE_STOPLIST:
            continue
        bigram = f"{w1} {w2}"
        for head, target_alias, category in _FUZZY_BIGRAM_CATEGORY_ALIASES:
            if w1 != head:
                continue
            score = _pair_similarity(bigram, target_alias)
            if score >= 85.0 and score > best_score:
                best_score = score
                best_category = category
    return best_category


def detect_query_category(query: str) -> str | None:
    """Detect primary appliance category mentioned in a user query."""
    if not query or not query.strip():
        return None
    lowered = query.casefold()
    folded = fold_query_text(query).casefold()
    cleaned_folded = _PREPOSITIONAL_APPLIANCE_ENV_RE.sub(" ", folded)

    # Rank by earliest mention first, then longest alias at that position.
    ranked_hits: list[tuple[int, int, str]] = []
    for category, aliases in _CATEGORY_ALIASES.items():
        for alias in aliases:
            match = re.search(rf"\b{re.escape(alias)}\b", cleaned_folded)
            if match:
                ranked_hits.append((match.start(), -len(alias), category))

    if ranked_hits:
        ranked_hits.sort()
        return ranked_hits[0][2]

    for category, aliases in _ACCENTED_ONLY_CATEGORY_ALIASES.items():
        for alias in aliases:
            if re.search(rf"\b{re.escape(alias)}\b", lowered, flags=re.UNICODE):
                return category

    return _fuzzy_bigram_category(cleaned_folded)
