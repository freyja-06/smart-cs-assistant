"""Layer 5: tenant-safe deterministic catalog source selection."""

import re
from typing import Literal

from app.config import PipelineTuningSettings
from app.schemas.catalog import DocumentCatalogEntry
from app.services.document_catalog import DocumentCatalogCache, infer_entry_brand
from app.services.orchestration.state import IntentType, QuerySubTask
from app.services.query_engine.query_normalizer import detect_query_category
from pydantic import BaseModel, Field

_INTENT_DOC_TYPES = {
    IntentType.ERROR_CODE_LOOKUP: ("manual", "guide", "safety", "faq", "other"),
    IntentType.TROUBLESHOOTING: ("manual", "guide", "safety", "faq", "other"),
    IntentType.MANUAL_USAGE: ("manual", "guide", "faq", "safety", "other"),
    IntentType.SPECIFICATION: ("catalog", "dimensions", "manual", "guide", "other"),
    IntentType.WARRANTY: ("warranty_policy",),
    IntentType.COMPARISON: (
        "manual",
        "catalog",
        "dimensions",
        "guide",
        "warranty_policy",
    ),
}


class SourceSelectionOutcome(BaseModel):
    selected_document_ids: list[str] = Field(default_factory=list)
    source_selection_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    catalog_state: Literal["unavailable", "empty", "populated"] = "unavailable"
    warnings: list[str] = Field(default_factory=list)
    matched_doc_types: list[str] = Field(default_factory=list)


def _entry_brand(entry: DocumentCatalogEntry) -> str | None:
    return infer_entry_brand(entry)


def _overlap(query: str, entry: DocumentCatalogEntry) -> float:
    q = set(re.findall(r"[^\W_]+", query.casefold(), flags=re.UNICODE))
    h = " ".join([entry.normalized_file_name, *entry.section_titles]).casefold()
    tokens = set(re.findall(r"[^\W_]+", h, flags=re.UNICODE))
    return len(q & tokens) / max(1, len(q))


_category_from_query = detect_query_category


def select_catalog_sources(  # noqa: C901
    sub_task: QuerySubTask,
    catalog_cache: DocumentCatalogCache,
    *,
    tenant_scope: str = "default",
    tuning: PipelineTuningSettings | None = None,
) -> SourceSelectionOutcome:
    cfg = tuning or PipelineTuningSettings()
    index = catalog_cache.get_memory_index()
    allowed = {item.strip().casefold() for item in cfg.allowed_tenant_scopes}
    state = (
        "unavailable"
        if index.version is None
        else "populated" if index.entries_by_id else "empty"
    )
    if tenant_scope.strip().casefold() not in allowed:
        return SourceSelectionOutcome(
            catalog_state=state, warnings=[f"tenant_scope_denied:{tenant_scope}"]
        )
    if index.version is None:
        return SourceSelectionOutcome(
            catalog_state="unavailable", warnings=["catalog_unavailable"]
        )
    if not index.entries_by_id:
        return SourceSelectionOutcome(catalog_state="empty", warnings=["catalog_empty"])

    warnings: list[str] = []
    types = list(sub_task.document_types) or list(
        _INTENT_DOC_TYPES.get(sub_task.intent, ())
    )
    model_key = sub_task.product_model.casefold() if sub_task.product_model else None
    brand_key = sub_task.brand.casefold() if sub_task.brand else None
    if model_key:
        model_entries = list(index.entries_by_model.get(model_key, ()))
        if brand_key:
            pool = [
                e
                for e in model_entries
                if (_entry_brand(e) or "").casefold() == brand_key
            ]
            if not pool:
                return SourceSelectionOutcome(
                    catalog_state="populated",
                    warnings=[
                        f"brand_model_mismatch:{sub_task.brand}:{sub_task.product_model}"
                    ],
                )
        else:
            brands = {
                (_entry_brand(e) or "").casefold()
                for e in model_entries
                if _entry_brand(e)
            }
            if len(brands) >= 2:
                return SourceSelectionOutcome(
                    catalog_state="populated",
                    warnings=[
                        f"ambiguous_model_across_brands:{sub_task.product_model}"
                    ],
                )
            pool = model_entries
        if sub_task.include_general_docs or sub_task.intent == IntentType.WARRANTY:
            inferred_brand = brand_key
            if not inferred_brand and pool:
                b = _entry_brand(pool[0])
                inferred_brand = b.casefold() if b else None
            if inferred_brand:
                existing_ids = {e.document_id for e in pool}
                for entry in index.entries_by_brand.get(inferred_brand, ()):
                    if (
                        entry.product_model is None
                        and entry.document_id not in existing_ids
                    ):
                        pool.append(entry)
                        existing_ids.add(entry.document_id)
    elif brand_key:
        pool = list(index.entries_by_brand.get(brand_key, ()))
    else:
        pool = list(index.entries_by_id.values())

    if (
        not model_key
        and sub_task.intent != IntentType.WARRANTY
        and sub_task.document_types != ["warranty_policy"]
    ):
        category = detect_query_category(sub_task.query)
        if category:
            category_pool = [e for e in pool if e.category == category]
            if not category_pool:
                if brand_key and pool:
                    return SourceSelectionOutcome(
                        catalog_state="populated",
                        warnings=[
                            f"brand_category_mismatch:{sub_task.brand}:{category}"
                        ],
                    )
                if not brand_key:
                    return SourceSelectionOutcome(
                        catalog_state="populated",
                        warnings=[f"no_documents_for_category:{category}"],
                    )
            else:
                pool = category_pool

    if types:
        typed = [e for e in pool if e.doc_type in types]
        if typed:
            pool = typed
        elif sub_task.intent == IntentType.WARRANTY:
            return SourceSelectionOutcome(
                catalog_state="populated",
                warnings=["no_warranty_policy_document_for_scope"],
            )

    ready = [e for e in pool if e.retrieval_ready]
    warnings.extend(
        f"document_not_ready:{e.file_name}:status={e.status}"
        for e in pool
        if not e.retrieval_ready
    )
    if not ready:
        return SourceSelectionOutcome(
            catalog_state="populated",
            warnings=warnings or ["no_retrieval_ready_documents"],
        )

    stable = sorted(ready, key=lambda e: e.document_id)
    priorities = {doc_type: len(types) - i for i, doc_type in enumerate(types)}
    ranked = sorted(
        stable,
        key=lambda e: (
            int(
                bool(
                    model_key
                    and e.product_model
                    and e.product_model.casefold() == model_key
                )
            ),
            priorities.get(e.doc_type, 0),
            round(_overlap(sub_task.query, e), 6),
        ),
        reverse=True,
    )
    if len(ranked) > cfg.max_selected_sources:
        warnings.append(f"sources_capped:{len(ranked)}_to_{cfg.max_selected_sources}")
    selected = ranked[: cfg.max_selected_sources]
    confidence = (
        0.98
        if model_key
        and any(
            e.product_model and e.product_model.casefold() == model_key
            for e in selected
        )
        else 0.90 if brand_key else 0.70
    )
    return SourceSelectionOutcome(
        selected_document_ids=[e.document_id for e in selected],
        source_selection_confidence=confidence,
        catalog_state="populated",
        warnings=warnings,
        matched_doc_types=list(dict.fromkeys(e.doc_type for e in selected)),
    )
