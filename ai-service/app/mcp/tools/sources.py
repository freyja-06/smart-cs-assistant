from typing import Any

from app.schemas.ticket_metadata import valid_ticket_metadata


def indexed_source(row: dict[str, Any]) -> dict[str, Any] | None:
    # The search output has display defaults; only trust actual indexed metadata.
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
