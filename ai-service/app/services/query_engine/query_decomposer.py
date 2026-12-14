"""Layer 4: deterministic multi-source query decomposition (max 4 sub-tasks)."""

import re

from app.services.document_catalog import CatalogMemoryIndex
from app.services.orchestration.state import (
    IntentType,
    QueryState,
    QueryStrategy,
    QuerySubTask,
)

_MANUAL_DOC_TYPES = ["manual", "guide", "safety", "faq"]
_SPEC_DOC_TYPES = ["catalog", "dimensions", "manual", "guide"]
_WARRANTY_DOC_TYPES = ["warranty_policy"]
_WARRANTY_QUERY_SIGNAL_RE = re.compile(
    r"\b(?:bảo\s+hành|bao\s+hanh|bh|đổi\s+trả|doi\s+tra|đổi\s+mới|doi\s+moi|"
    r"hoàn\s+tiền|hoan\s+tien|warranty|ttbh|khbhđt|khbhdt)\b",
    re.IGNORECASE | re.UNICODE,
)


def _enrich_warranty_slot_query(state: QueryState, query: str) -> str:
    """Append warranty context when turn 2 only supplied a bare brand/model."""
    if (
        state.intent != IntentType.WARRANTY
        or not state.resolved_from_history
        or _WARRANTY_QUERY_SIGNAL_RE.search(query)
    ):
        return query
    for turn in reversed(state.history[-6:]):
        if not isinstance(turn, dict):
            continue
        role = turn.get("role")
        if role is not None and str(role).strip().casefold() != "user":
            continue
        content = str(turn.get("content") or "").strip()
        if content and len(content.split()) <= 16:
            if "thời hạn" not in content.casefold() and "bao lâu" in content.casefold():
                return f"{query} {content} chính sách thời hạn bảo hành"
            return f"{query} {content}"
    return f"{query} chính sách thời hạn bảo hành"


def _enrich_followup_slot_query(state: QueryState, query: str) -> str:
    """Append prior user question context when turn 2 only supplied brand/model."""
    if not state.resolved_from_history or len(query.split()) > 8:
        return query
    for turn in reversed(state.history[-6:]):
        if not isinstance(turn, dict):
            continue
        role = turn.get("role")
        if role is not None and str(role).strip().casefold() != "user":
            continue
        content = str(turn.get("content") or "").strip()
        if not content or len(content.split()) > 24:
            continue
        if content.casefold() in query.casefold():
            return query
        return f"{content} {query}"
    return query


def _dedupe_canonical(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        key = value.casefold()
        if key not in seen:
            seen.add(key)
            result.append(value)
    return result


def _doc_types_for_intent(intent: IntentType, explicit: list[str]) -> list[str]:
    if intent == IntentType.WARRANTY:
        return list(_WARRANTY_DOC_TYPES)
    explicit_non_warranty: list[str] = []
    if explicit:
        explicit_non_warranty = [dt for dt in explicit if dt != "warranty_policy"]
        if intent == IntentType.SPECIFICATION:
            return list(dict.fromkeys([*_SPEC_DOC_TYPES, *explicit_non_warranty]))
        if "safety" in explicit_non_warranty:
            return list(dict.fromkeys([*_MANUAL_DOC_TYPES, *explicit_non_warranty]))
        if explicit_non_warranty:
            return explicit_non_warranty
    if intent == IntentType.SPECIFICATION:
        return list(_SPEC_DOC_TYPES)
    if intent == IntentType.COMPARISON:
        return ["manual", "catalog", "dimensions", "guide"]
    return list(_MANUAL_DOC_TYPES)


def _infer_brand_for_model(
    model_code: str,
    confirmed_brands: list[str],
    catalog_index: CatalogMemoryIndex | None,
) -> str | None:
    if catalog_index is not None:
        for entry in catalog_index.entries_by_model.get(model_code.casefold(), ()):
            brand = (entry.brand or entry.manufacturer or "").strip()
            if brand:
                return brand
    return confirmed_brands[0] if len(confirmed_brands) == 1 else None


def decompose_query(  # noqa: C901
    state: QueryState,
    *,
    max_sub_queries: int = 4,
    catalog_index: CatalogMemoryIndex | None = None,
) -> list[QuerySubTask]:
    """Decompose multi-source queries into isolated, scoped sub-tasks."""
    max_sub_queries = min(max_sub_queries, 4)
    entities = state.resolved_entities
    brands = _dedupe_canonical(
        [
            e.canonical_value
            for e in entities
            if e.entity_type == "brand" and e.is_confirmed and e.canonical_value
        ]
    )
    models = _dedupe_canonical(
        [
            e.canonical_value
            for e in entities
            if e.entity_type == "product_model" and e.is_confirmed and e.canonical_value
        ]
    )
    errors = [
        e.canonical_value
        for e in entities
        if e.entity_type == "error_code" and e.is_confirmed and e.canonical_value
    ]
    primary_error = errors[0] if errors else None
    query = state.normalized_query or state.raw_query

    def task(
        number,
        intent,
        brand=None,
        model=None,
        doc_types=None,
        general=False,
        task_entities=None,
        error_code=primary_error,
        scoped_query=None,
    ):
        return QuerySubTask(
            sub_query_id=f"Q{number}",
            query=scoped_query or query,
            intent=intent,
            document_types=doc_types
            or _doc_types_for_intent(
                intent,
                (
                    state.extracted_doc_types
                    if intent == IntentType.WARRANTY
                    else [
                        dt
                        for dt in state.extracted_doc_types
                        if dt != "warranty_policy"
                    ]
                ),
            ),
            brand=brand,
            product_model=model,
            error_code=error_code,
            include_general_docs=general,
            entities=task_entities or list(entities),
        )

    if state.strategy != QueryStrategy.MULTI_SOURCE:
        model = models[0] if models else None
        brand = (
            brands[0]
            if brands
            else (
                _infer_brand_for_model(model, brands, catalog_index) if model else None
            )
        )
        scoped_query = query
        if primary_error and not re.search(
            rf"(?<![A-Za-z0-9]){re.escape(primary_error)}(?![A-Za-z0-9])",
            query,
            flags=re.IGNORECASE,
        ):
            scoped_query = f"{query} lỗi {primary_error}"
        elif state.intent == IntentType.WARRANTY and state.resolved_from_history:
            scoped_query = _enrich_warranty_slot_query(state, scoped_query)
        elif state.resolved_from_history and state.intent in {
            IntentType.MANUAL_USAGE,
            IntentType.TROUBLESHOOTING,
            IntentType.SPECIFICATION,
        }:
            scoped_query = _enrich_followup_slot_query(state, scoped_query)
        return [
            task(
                1,
                state.intent,
                brand,
                model,
                general=state.intent == IntentType.WARRANTY,
                scoped_query=scoped_query,
            )
        ]

    intents = [state.intent, *state.secondary_intents]
    has_warranty = IntentType.WARRANTY in intents
    technical = [
        i
        for i in intents
        if i
        in {
            IntentType.ERROR_CODE_LOOKUP,
            IntentType.TROUBLESHOOTING,
            IntentType.MANUAL_USAGE,
            IntentType.SPECIFICATION,
        }
    ]
    if len(models) >= 2:
        target = (
            technical[0]
            if technical
            else (IntentType.WARRANTY if has_warranty else state.intent)
        )
        return [
            task(
                i + 1,
                target,
                _infer_brand_for_model(model, brands, catalog_index),
                model,
                general=target == IntentType.WARRANTY,
                task_entities=[
                    e
                    for e in entities
                    if (e.entity_type == "product_model" and e.canonical_value == model)
                    or (
                        e.entity_type == "brand"
                        and e.canonical_value
                        == _infer_brand_for_model(model, brands, catalog_index)
                    )
                    or e.entity_type == "error_code"
                ],
            )
            for i, model in enumerate(models[:max_sub_queries])
        ]
    if len(brands) >= 2 and (
        IntentType.COMPARISON in intents or IntentType.WARRANTY in intents
    ):
        target = IntentType.WARRANTY if has_warranty else IntentType.COMPARISON
        return [
            task(
                i + 1,
                target,
                brand,
                general=target == IntentType.WARRANTY,
                task_entities=[
                    e
                    for e in entities
                    if e.entity_type == "brand" and e.canonical_value == brand
                ],
            )
            for i, brand in enumerate(brands[:max_sub_queries])
        ]

    model = models[0] if models else None
    brand = (
        brands[0]
        if brands
        else (_infer_brand_for_model(model, brands, catalog_index) if model else None)
    )
    tasks = []
    unique_errors = list(dict.fromkeys(error.upper() for error in errors))
    if len(unique_errors) >= 2:
        target = technical[0] if technical else state.intent
        for error in unique_errors[:max_sub_queries]:
            scoped_query = query
            for other_err in unique_errors:
                if other_err != error:
                    pattern = rf"(?<![A-Za-z0-9]){re.escape(other_err)}(?![A-Za-z0-9])"
                    scoped_query = re.sub(
                        pattern, " ", scoped_query, flags=re.IGNORECASE
                    )
            scoped_query = re.sub(r"\s+", " ", scoped_query).strip()
            scoped_query = (
                scoped_query or f"{brand or ''} {model or ''} lỗi {error}".strip()
            )
            tasks.append(
                task(
                    len(tasks) + 1,
                    target,
                    brand,
                    model,
                    error_code=error,
                    scoped_query=scoped_query,
                    task_entities=[
                        entity
                        for entity in entities
                        if entity.entity_type != "error_code"
                        or (
                            entity.is_confirmed
                            and entity.canonical_value
                            and entity.canonical_value.upper() == error
                        )
                    ],
                )
            )
    elif technical:
        tasks.append(task(1, technical[0], brand, model))
    if has_warranty and len(tasks) < max_sub_queries:
        tasks.append(
            task(
                len(tasks) + 1,
                IntentType.WARRANTY,
                brand,
                model,
                doc_types=_WARRANTY_DOC_TYPES,
                general=True,
            )
        )
    return tasks or [
        task(1, state.intent, brand, model, general=state.intent == IntentType.WARRANTY)
    ]
