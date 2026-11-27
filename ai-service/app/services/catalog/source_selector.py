"""Layer 5: tenant-safe deterministic catalog source selection."""

import re
from difflib import SequenceMatcher
from typing import Literal

from app.config import PipelineTuningSettings
from app.schemas.catalog import DocumentCatalogEntry
from app.services.document_catalog import DocumentCatalogCache, infer_entry_brand
from app.services.orchestration.state import IntentType, QuerySubTask
from app.services.query_engine.query_normalizer import fold_query_text
from pydantic import BaseModel, Field

try:
    from rapidfuzz import fuzz as _rf_fuzz
except ImportError:  # pragma: no cover
    _rf_fuzz = None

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


_CATEGORY_ALIASES = {
    "fryer": ("noi chien", "airfryer", "air fryer"),
    "washing_machine": ("may giat",),
    "air_conditioner": ("dieu hoa", "may lanh", "dan lanh"),
    "network_device": ("router", "thiet bi mang", "bo phat wifi"),
}
_ACCENTED_ONLY_ALIASES = {
    "fryer": ("nồi",),
}
_FUZZY_BIGRAM_ALIASES: tuple[tuple[str, str, str], ...] = (
    ("may", "may giat", "washing_machine"),
    ("may", "may lanh", "air_conditioner"),
    ("dieu", "dieu hoa", "air_conditioner"),
    ("dan", "dan lanh", "air_conditioner"),
    ("noi", "noi chien", "fryer"),
)


def _pair_ratio(left: str, right: str) -> float:
    if _rf_fuzz is not None:
        return float(_rf_fuzz.ratio(left, right))
    return SequenceMatcher(None, left, right).ratio() * 100.0


def _category_from_query(query: str) -> str | None:
    lowered = query.casefold()
    folded = fold_query_text(query).casefold()
    matches: list[tuple[int, str]] = [
        (len(alias), category)
        for category, aliases in _CATEGORY_ALIASES.items()
        for alias in aliases
        if re.search(rf"\b{re.escape(alias)}\b", folded)
    ]
    if not matches:
        matches.extend(
            (len(alias), category)
            for category, aliases in _ACCENTED_ONLY_ALIASES.items()
            for alias in aliases
            if re.search(rf"\b{re.escape(alias)}\b", lowered, flags=re.UNICODE)
        )
    if matches:
        return max(matches)[1]

    words = re.findall(r"[a-z0-9]+", folded)
    best_score = 0.0
    best_category: str | None = None
    for idx in range(len(words) - 1):
        w1, w2 = words[idx], words[idx + 1]
        bigram = f"{w1} {w2}"
        for head, target_alias, category in _FUZZY_BIGRAM_ALIASES:
            if w1 != head:
                continue
            score = _pair_ratio(bigram, target_alias)
            if score >= 85.0 and score > best_score:
                best_score = score
                best_category = category
    return best_category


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

    if not model_key and not brand_key:
        category = _category_from_query(sub_task.query)
        if category:
            category_pool = [e for e in pool if e.category == category]
            if not category_pool:
                return SourceSelectionOutcome(
                    catalog_state="populated",
                    warnings=[f"no_documents_for_category:{category}"],
                )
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
