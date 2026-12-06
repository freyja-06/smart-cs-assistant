"""Layer 7A: build provenance-rich EvidenceItems and extract safety warnings."""

from typing import Any

from app.config import PipelineTuningSettings
from app.core.hybrid_search import extract_structured_error_guidance
from app.schemas.ticket_metadata import valid_ticket_metadata
from app.services.orchestration.state import EvidenceItem, IntentType, QuerySubTask

EXCLUSION_KEYWORDS: tuple[str, ...] = (
    "không thuộc điều kiện bảo hành",
    "không bao gồm",
    "không áp dụng",
    "không được bảo hành",
    "từ chối bảo hành",
)

SAFETY_WARNING_DOCUMENT_TYPES = frozenset(
    {"manual", "guide", "faq", "safety", "error_code", "troubleshooting"}
)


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
    focused = "\n".join(
        line
        for line in lines
        if not any(marker in line.casefold() for marker in guidance_markers)
    ).strip()
    return focused or content


def _coerce_page_number(raw_value: Any) -> int | None:
    """Return a positive page number or None; never fabricate a page."""
    if raw_value is None or isinstance(raw_value, bool):
        return None
    try:
        page = int(raw_value)
    except (TypeError, ValueError):
        return None
    return page if page >= 1 else None


def extract_safety_warning(
    sub_tasks: list[QuerySubTask],
    items: list[EvidenceItem],
) -> str | None:
    """Aggregate schema-valid safety notes from the supplied evidence items."""
    if not items:
        return None
    code = next((task.error_code for task in sub_tasks if task.error_code), "") or ""
    tasks_by_id = {task.sub_query_id: task for task in sub_tasks}
    safety_items = [
        item
        for item in items
        if item.document_type.casefold() != "warranty_policy"
        and item.sub_query_id in tasks_by_id
        and tasks_by_id[item.sub_query_id].intent != IntentType.WARRANTY
        and (
            tasks_by_id[item.sub_query_id].intent
            in {IntentType.ERROR_CODE_LOOKUP, IntentType.TROUBLESHOOTING}
            or item.document_type.casefold() == "safety"
        )
    ]
    if not safety_items:
        return None
    _, _, safety_notes = extract_structured_error_guidance(
        code, [{"content": item.content} for item in safety_items]
    )
    cleaned: list[str] = []
    seen: set[str] = set()
    for note in safety_notes:
        text = " ".join(note.split()).strip()
        strong_markers = (
            "cảnh báo",
            "nguy hiểm",
            "thận trọng",
            "warning",
            "caution",
            "danger",
            "ngắt nguồn",
            "rút phích",
            "điện giật",
            "cháy nổ",
            "khóa van",
        )
        fragment = text and text[0].islower()
        if fragment and not any(marker in text.casefold() for marker in strong_markers):
            continue
        if text and text.casefold() not in seen:
            seen.add(text.casefold())
            cleaned.append(text)
    combined = "\n".join(cleaned)[:4000].strip()
    if not combined:
        return None
    if not valid_ticket_metadata("safetyWarningEvent", {"safety_warning": combined}):
        return None
    return combined


def build_evidence_items(  # noqa: C901
    sub_tasks: list[QuerySubTask],
    raw_results_by_subquery: dict[str, list[dict[str, Any]]],
    tuning: PipelineTuningSettings,
) -> tuple[list[EvidenceItem], str | None]:
    """Build deduped, chunk-index-ordered EvidenceItems and optional safety_warning."""
    built_items: list[EvidenceItem] = []
    ev_counter = 0

    for sub_task in sub_tasks:
        raw_rows = raw_results_by_subquery.get(sub_task.sub_query_id, [])
        if not raw_rows:
            continue

        best_by_chunk: dict[str, dict[str, Any]] = {}
        for row in raw_rows:
            chunk_id = str(row.get("chunk_id") or "").strip()
            if not chunk_id:
                continue
            existing = best_by_chunk.get(chunk_id)
            if existing is None or float(row.get("rrf_score") or 0.0) > float(
                existing.get("rrf_score") or 0.0
            ):
                best_by_chunk[chunk_id] = row

        ranked_rows = sorted(
            best_by_chunk.values(),
            key=lambda row: (
                -int(bool(sub_task.error_code) and bool(row.get("exact_match_hit"))),
                -float(row.get("rrf_score") or 0.0),
                -float(row.get("vector_score") or row.get("similarity_score") or 0.0),
                str(row.get("chunk_id") or ""),
            ),
        )[: tuning.max_chunks_per_subquery]

        rank_map = {
            str(row["chunk_id"]): index
            for index, row in enumerate(ranked_rows, start=1)
        }
        ordered_rows = sorted(
            ranked_rows,
            key=lambda row: (
                str(row.get("document_id") or ""),
                int(row.get("chunk_index") or 0),
            ),
        )

        for row in ordered_rows:
            meta = row.get("metadata") or {}
            content = str(row.get("content") or "").strip()
            if sub_task.intent == IntentType.WARRANTY and content:
                content = focus_exclusion_content(content, sub_task.query)

            ev_counter += 1
            vec_score = row.get("vector_score")
            if vec_score is None:
                vec_score = row.get("similarity_score")
            section_title = meta.get("section_title") or row.get("section_title")
            built_items.append(
                EvidenceItem(
                    evidence_id=f"EV-{ev_counter:03d}",
                    sub_query_id=sub_task.sub_query_id,
                    document_id=str(row.get("document_id") or ""),
                    chunk_id=str(row.get("chunk_id") or ""),
                    chunk_index=int(row.get("chunk_index") or 0),
                    content=content,
                    file_name=str(meta.get("file_name") or row.get("file_name") or ""),
                    brand=sub_task.brand,
                    product_model=meta.get("product_model") or row.get("product_model"),
                    document_type=str(
                        meta.get("doc_type") or row.get("doc_type") or "other"
                    ),
                    section_title=str(section_title) if section_title else None,
                    page_number=_coerce_page_number(
                        meta.get("page_number") or row.get("page_number")
                    ),
                    vector_score=float(vec_score) if vec_score is not None else None,
                    lexical_score=(
                        float(row["lexical_score"])
                        if row.get("lexical_score") is not None
                        else None
                    ),
                    rrf_score=(
                        float(row["rrf_score"])
                        if row.get("rrf_score") is not None
                        else None
                    ),
                    fusion_rank=rank_map.get(str(row.get("chunk_id") or "")),
                    source_status=str(row.get("source_status") or "completed"),
                    exact_match_hit=bool(row.get("exact_match_hit", False)),
                )
            )

    if len(built_items) > tuning.max_total_context_chunks:
        ranked_items = sorted(
            built_items,
            key=lambda item: (
                item.fusion_rank or 0,
                next(
                    index
                    for index, task in enumerate(sub_tasks)
                    if task.sub_query_id == item.sub_query_id
                ),
            ),
        )[: tuning.max_total_context_chunks]
        selected_ids = {id(item) for item in ranked_items}
        built_items = [item for item in built_items if id(item) in selected_ids]
        for index, item in enumerate(built_items, start=1):
            item.evidence_id = f"EV-{index:03d}"

    safety_warning = extract_safety_warning(sub_tasks, built_items)
    return built_items, safety_warning
