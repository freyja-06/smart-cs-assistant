"""Layer 7B: multi-signal EvidenceValidator with k-normalized RRF and conflict checks."""

import re

from app.config import PipelineTuningSettings
from app.services.evidence.citation_builder import (
    build_validated_citations,
    evidence_to_citation,
)
from app.services.evidence.evidence_builder import extract_safety_warning
from app.services.orchestration.state import (
    EvidenceBundle,
    EvidenceItem,
    EvidenceStatus,
    IntentType,
    QueryState,
    QuerySubTask,
    SubQueryEvidenceResult,
)
from app.services.query_engine.query_normalizer import error_code_token_pattern

_DURATION_PATTERN = re.compile(
    r"\b(\d{1,3})\s*(tháng|năm|ngày)\b",
    re.IGNORECASE | re.UNICODE,
)


def compute_effective_min_rrf(tuning: PipelineTuningSettings) -> float:
    """Scale min_evidence_rrf_score inversely with rrf_k to preserve rank cutoff."""
    return tuning.min_evidence_rrf_score * (
        (tuning.rrf_scale_reference_k + 1) / (tuning.rrf_k + 1)
    )


def _scope_similarity_floor(
    sub_task: QuerySubTask, tuning: PipelineTuningSettings
) -> float:
    if sub_task.include_general_docs and "warranty_policy" in sub_task.document_types:
        return tuning.min_sim_warranty_general
    if sub_task.product_model or sub_task.selected_document_ids:
        return tuning.min_sim_model_scoped
    if sub_task.brand:
        return tuning.min_sim_brand_scoped
    return tuning.min_sim_unscoped


def _has_integrity(item: EvidenceItem) -> bool:
    """Fail closed: reject evidence without real provenance or content."""
    if not item.content or not item.content.strip():
        return False
    if not item.file_name or not item.file_name.strip():
        return False
    if item.page_number is None or item.page_number < 1:
        return False
    return True


def _contains_exact_error_code(content: str, error_code: str) -> bool:
    body = error_code_token_pattern(error_code)
    pattern = rf"(?<![A-Za-z0-9]){body}(?![A-Za-z0-9])"
    return bool(re.search(pattern, content, flags=re.IGNORECASE))


def _detect_duration_conflict(items: list[EvidenceItem]) -> str | None:
    """Detect conflicting numeric durations across >= 2 distinct documents."""
    by_doc: dict[str, dict[str, set[str]]] = {}
    for item in items:
        for num, unit in _DURATION_PATTERN.findall(item.content):
            by_doc.setdefault(item.document_id, {}).setdefault(
                unit.casefold(), set()
            ).add(num)
    if len(by_doc) < 2:
        return None
    docs = list(by_doc.items())
    first_doc, first_values = docs[0]
    for other_doc, other_values in docs[1:]:
        for unit in set(first_values) & set(other_values):
            if first_values[unit].isdisjoint(other_values[unit]):
                return (
                    f"Conflicting {unit} values between documents "
                    f"{first_doc} ({sorted(first_values[unit])}) and "
                    f"{other_doc} ({sorted(other_values[unit])})"
                )
    return None


def _resolved_safety_warning(
    sub_tasks: list[QuerySubTask],
    valid_items: list[EvidenceItem],
    provided: str | None,
) -> str | None:
    """Return a safety warning grounded exclusively in validated evidence."""
    derived = extract_safety_warning(sub_tasks, valid_items)
    if derived is None:
        return None
    candidate = (provided or "").strip()
    if candidate and candidate.casefold() in derived.casefold():
        return candidate
    return derived


def validate_evidence_bundle(  # noqa: C901
    state: QueryState,
    items: list[EvidenceItem],
    safety_warning: str | None,
    tuning: PipelineTuningSettings,
) -> tuple[EvidenceBundle, float]:
    """Validate provenance, k-normalized RRF and per-subquery status."""
    effective_min_rrf = compute_effective_min_rrf(tuning)
    items_by_sq: dict[str, list[EvidenceItem]] = {}
    for item in items:
        items_by_sq.setdefault(item.sub_query_id, []).append(item)

    sub_tasks = state.sub_tasks or [
        QuerySubTask(
            sub_query_id="Q1",
            query=state.normalized_query or state.raw_query,
            intent=state.intent,
        )
    ]

    valid_items: list[EvidenceItem] = []
    sub_results: list[SubQueryEvidenceResult] = []

    for sub_task in sub_tasks:
        sq_items = items_by_sq.get(sub_task.sub_query_id, [])
        allowed_docs = set(sub_task.selected_document_ids)
        sim_floor = _scope_similarity_floor(sub_task, tuning)

        passed: list[EvidenceItem] = []
        for item in sq_items:
            if not _has_integrity(item):
                continue
            if item.source_status != "completed":
                continue
            if allowed_docs and item.document_id not in allowed_docs:
                continue
            if evidence_to_citation(item) is None:
                continue

            rrf_ok = (item.rrf_score or 0.0) >= effective_min_rrf
            vec_ok = (item.vector_score or 0.0) >= sim_floor
            exact_fts_ok = item.exact_match_hit and (item.lexical_score or 0.0) > 0.0
            if not (rrf_ok or vec_ok or exact_fts_ok):
                continue

            passed.append(item)

        if sub_task.intent == IntentType.ERROR_CODE_LOOKUP and sub_task.error_code:
            exact_code_items = [
                item
                for item in passed
                if _contains_exact_error_code(item.content, sub_task.error_code)
            ]
            if not exact_code_items:
                sub_results.append(
                    SubQueryEvidenceResult(
                        sub_query_id=sub_task.sub_query_id,
                        query=sub_task.query,
                        status=EvidenceStatus.NOT_FOUND,
                        evidence_ids=[],
                        missing_reason=(
                            "error_code_not_found_in_indexed_docs:"
                            f"{sub_task.error_code}"
                        ),
                    )
                )
                continue
            passed = exact_code_items

        if not passed:
            sub_results.append(
                SubQueryEvidenceResult(
                    sub_query_id=sub_task.sub_query_id,
                    query=sub_task.query,
                    status=EvidenceStatus.NOT_FOUND,
                    evidence_ids=[],
                    missing_reason="no_sufficient_evidence",
                )
            )
            continue

        conflict_note = (
            _detect_duration_conflict(passed)
            if tuning.conflict_detection_enabled
            else None
        )
        valid_items.extend(passed)
        sub_results.append(
            SubQueryEvidenceResult(
                sub_query_id=sub_task.sub_query_id,
                query=sub_task.query,
                status=(
                    EvidenceStatus.CONFLICTED
                    if conflict_note
                    else EvidenceStatus.SUFFICIENT
                ),
                evidence_ids=[item.evidence_id for item in passed],
                conflict_note=conflict_note,
            )
        )

    statuses = [result.status for result in sub_results]
    if not statuses or all(status == EvidenceStatus.NOT_FOUND for status in statuses):
        overall = EvidenceStatus.NOT_FOUND
        sufficiency = 0.0
    elif any(status == EvidenceStatus.CONFLICTED for status in statuses):
        overall = EvidenceStatus.CONFLICTED
        sufficiency = 0.5
    elif all(status == EvidenceStatus.SUFFICIENT for status in statuses):
        overall = EvidenceStatus.SUFFICIENT
        sufficiency = 1.0
    else:
        overall = EvidenceStatus.PARTIAL
        sufficient = sum(
            1 for status in statuses if status == EvidenceStatus.SUFFICIENT
        )
        sufficiency = round(sufficient / len(statuses), 4)

    bundle = EvidenceBundle(
        overall_status=overall,
        items=valid_items,
        sub_query_results=sub_results,
        citations=build_validated_citations(valid_items),
        safety_warning=_resolved_safety_warning(sub_tasks, valid_items, safety_warning),
    )
    return bundle, sufficiency
