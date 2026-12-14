"""Exact and unambiguous normalized/sub-code matching against CatalogMemoryIndex."""

import re
from typing import Literal

from app.services.document_catalog import CatalogMemoryIndex
from app.services.orchestration.state import EntityResolutionItem


def _compact_key(value: str) -> str:
    return re.sub(r"[\s-]+", "", value.casefold())


def match_exact_or_subcode(
    entity_type: Literal["brand", "product_model"],
    raw_value: str,
    index: CatalogMemoryIndex,
) -> EntityResolutionItem | None:
    """Match exact canonical value or unique slash-separated model sub-code."""
    cleaned = raw_value.strip()
    if not cleaned:
        return None
    key = cleaned.casefold()

    if entity_type == "brand":
        canonical = index.brands_casefold_map.get(key)
        match_type: Literal["exact", "normalized_exact"] = "exact"
        confidence = 1.0
        if canonical is None:
            compact = _compact_key(cleaned)
            for candidate_key, candidate in index.brands_casefold_map.items():
                if compact and _compact_key(candidate_key) == compact:
                    canonical = candidate
                    match_type = "normalized_exact"
                    confidence = 0.98
                    break
        if canonical:
            return EntityResolutionItem(
                entity_type="brand",
                original_value=raw_value,
                canonical_value=canonical,
                match_type=match_type,
                confidence=confidence,
                is_confirmed=True,
            )
        return None

    canonical = index.models_casefold_map.get(key)
    if canonical:
        return EntityResolutionItem(
            entity_type="product_model",
            original_value=raw_value,
            canonical_value=canonical,
            match_type="exact",
            confidence=1.0,
            is_confirmed=True,
        )

    mapped_models = index.model_subcodes_map.get(key) or index.product_names_map.get(
        key
    )
    if not mapped_models:
        return None
    if len(mapped_models) == 1:
        return EntityResolutionItem(
            entity_type="product_model",
            original_value=raw_value,
            canonical_value=mapped_models[0],
            match_type="normalized_exact",
            confidence=0.95,
            is_confirmed=True,
        )

    return EntityResolutionItem(
        entity_type="product_model",
        original_value=raw_value,
        canonical_value=None,
        match_type="fuzzy",
        confidence=0.80,
        is_confirmed=False,
        candidates=list(mapped_models),
    )
