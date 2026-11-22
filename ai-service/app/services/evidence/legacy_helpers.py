"""Temporary bridge helpers preserved from legacy tools for Phases 1-3."""

import re
from typing import Any

from app.schemas.ticket_metadata import valid_ticket_metadata

DEFAULT_BRAND_ALIASES: dict[str, str] = {
    "asus": "ASUS",
    "lg": "LG",
    "panasonic": "Panasonic",
    "philips": "Philips",
    "philip": "Philips",
    "phillips": "Philips",
    "samsung": "Samsung",
}

ALL_BRANDS_MARKERS: tuple[str, ...] = (
    "các hãng",
    "các thương hiệu",
    "tất cả hãng",
    "tất cả các hãng",
    "tất cả thương hiệu",
    "tất cả các thương hiệu",
    "mọi hãng",
    "mọi thương hiệu",
)

EXCLUSION_KEYWORDS: tuple[str, ...] = (
    "không thuộc điều kiện bảo hành",
    "không bao gồm",
    "không áp dụng",
    "không được bảo hành",
)


def normalize_brand(query: str) -> str | None:
    for token in re.findall(r"[^\W_]+", query.casefold(), flags=re.UNICODE):
        if token in DEFAULT_BRAND_ALIASES:
            return DEFAULT_BRAND_ALIASES[token]
    return None


def brand_scope(query: str) -> str | None:
    known = normalize_brand(query)
    if known:
        return known

    patterns = (
        r"\b(?:hãng|thương hiệu)\s+([\w.-]+)",
        r"^\s*([A-Za-z][\w.-]{1,})\s*[,;:!-]?\s+(?:có|bảo hành|chính sách)\b",
    )
    for pattern in patterns:
        match = re.search(pattern, query, flags=re.IGNORECASE | re.UNICODE)
        if match:
            return match.group(1)
    return None


def is_all_brands_query(query: str) -> bool:
    normalized = " ".join(query.casefold().split())
    if not any(marker in normalized for marker in ALL_BRANDS_MARKERS):
        return False
    if normalize_brand(query) and not any(
        marker in normalized for marker in ("tất cả", "mọi")
    ):
        return False
    return True


def indexed_source(row: dict[str, Any]) -> dict[str, Any] | None:
    """Validate and extract citation metadata strictly from indexed chunk rows."""
    metadata = row.get("metadata") or {}
    content = row.get("content")
    if not isinstance(content, str) or not content.strip():
        return None
    section = metadata.get("section_title")
    source = {
        "file_name": metadata.get("file_name"),
        "page_number": metadata.get("page_number"),
        "doc_type": metadata.get("doc_type"),
        "section_title": section[:500] if isinstance(section, str) else None,
        "snippet": content[:500],
    }
    return source if valid_ticket_metadata("citation", source) else None


def focus_exclusion_content(content: str, query: str | None = None) -> str:
    """Narrow warranty policy text around exclusion clauses when asked."""
    if query is not None:
        normalized_query = query.casefold()
        if not any(phrase in normalized_query for phrase in EXCLUSION_KEYWORDS):
            return content

    normalized = content.casefold()
    positions = [
        normalized.find(phrase)
        for phrase in EXCLUSION_KEYWORDS
        if normalized.find(phrase) >= 0
    ]
    if not positions:
        return content

    first_position = min(positions)
    last_position = max(positions)
    start = content.rfind("\n", 0, first_position) + 1
    end = min(len(content), last_position + 600)
    next_line = content.find("\n", end)
    if next_line >= 0:
        end = next_line

    lines = content[start:end].strip().splitlines()
    guidance_markers = (
        "nên dùng",
        "không dùng cho nội dung",
        "thời gian hiển thị",
        "không nên vượt quá",
    )
    return "\n".join(
        line
        for line in lines
        if not any(marker in line.casefold() for marker in guidance_markers)
    ).strip()
