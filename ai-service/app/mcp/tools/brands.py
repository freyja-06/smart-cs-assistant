import re

_BRANDS = {
    "asus": "ASUS",
    "lg": "LG",
    "panasonic": "Panasonic",
    "philips": "Philips",
    "philip": "Philips",
    "phillips": "Philips",
    "samsung": "Samsung",
}
_ALL_BRANDS_MARKERS = (
    "các hãng",
    "các thương hiệu",
    "tất cả hãng",
    "tất cả các hãng",
    "tất cả thương hiệu",
    "tất cả các thương hiệu",
    "mọi hãng",
    "mọi thương hiệu",
)


def normalize_brand(query: str) -> str | None:
    for token in re.findall(r"[^\W_]+", query.casefold(), flags=re.UNICODE):
        if token in _BRANDS:
            return _BRANDS[token]
    return None


def brand_scope(query: str) -> str | None:
    known = normalize_brand(query)
    if known:
        return known

    patterns = (
        r"\b(?:hãng|thương hiệu)\s+([\w.-]+)",
        r"^\s*([A-Za-z][\w.-]{1,})\s*[,;:!-]?\s+"
        r"(?:có|bảo hành|chính sách)\b",
    )
    for pattern in patterns:
        match = re.search(pattern, query, flags=re.IGNORECASE | re.UNICODE)
        if match:
            return match.group(1)
    return None


def is_all_brands_query(query: str) -> bool:
    normalized = " ".join(query.casefold().split())
    if not any(marker in normalized for marker in _ALL_BRANDS_MARKERS):
        return False
    if normalize_brand(query) and not any(
        marker in normalized for marker in ("tất cả", "mọi")
    ):
        return False
    return True
