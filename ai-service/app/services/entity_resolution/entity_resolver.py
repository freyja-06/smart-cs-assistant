"""Layer 3 orchestrator: 5-step matching, confidence breakdown, clarification."""

from typing import Any

from app.config import PipelineTuningSettings
from app.services.document_catalog import DocumentCatalogCache
from app.services.entity_resolution.alias_matcher import match_verified_alias
from app.services.entity_resolution.exact_matcher import match_exact_or_subcode
from app.services.entity_resolution.fuzzy_matcher import search_fuzzy_candidates
from app.services.orchestration.state import (
    ConfidenceBreakdown,
    EntityResolutionItem,
    QueryState,
)


def resolve_entities(  # noqa: C901
    state: QueryState,
    catalog_cache: DocumentCatalogCache,
    tuning: PipelineTuningSettings,
) -> dict[str, Any]:
    """Resolve brands, product models, and error codes against RAM catalog index."""
    if state.is_prompt_injection:
        return {
            "resolved_entities": [],
            "confidence": ConfidenceBreakdown(
                intent_confidence=state.confidence.intent_confidence
            ),
            "requires_clarification": False,
            "clarification_reason": None,
            "clarification_candidates": [],
        }

    index = catalog_cache.get_memory_index()
    resolved: list[EntityResolutionItem] = []

    brand_confs: list[float] = []
    model_confs: list[float] = []
    error_confs: list[float] = []

    requires_clarification = state.requires_clarification
    clarification_reason = state.clarification_reason
    clarification_candidates = list(state.clarification_candidates)

    for raw_brand in state.extracted_brands:
        item = (
            match_exact_or_subcode("brand", raw_brand, index)
            or match_verified_alias("brand", raw_brand, index)
            or search_fuzzy_candidates(
                "brand",
                raw_brand,
                index,
                brand_auto_threshold=tuning.brand_fuzzy_auto_threshold,
                brand_ambiguity_margin=tuning.brand_ambiguity_margin,
                model_candidate_threshold=tuning.model_fuzzy_candidate_threshold,
            )
        )
        resolved.append(item)
        brand_confs.append(item.confidence)
        if not item.is_confirmed and item.candidates:
            requires_clarification = True
            clarification_reason = clarification_reason or "ambiguous_brand"
            for candidate in item.candidates:
                if candidate not in clarification_candidates:
                    clarification_candidates.append(candidate)

    for raw_model in state.extracted_models:
        item = (
            match_exact_or_subcode("product_model", raw_model, index)
            or match_verified_alias("product_model", raw_model, index)
            or search_fuzzy_candidates(
                "product_model",
                raw_model,
                index,
                brand_auto_threshold=tuning.brand_fuzzy_auto_threshold,
                brand_ambiguity_margin=tuning.brand_ambiguity_margin,
                model_candidate_threshold=tuning.model_fuzzy_candidate_threshold,
            )
        )
        resolved.append(item)
        model_confs.append(item.confidence)
        if not item.is_confirmed:
            requires_clarification = True
            clarification_reason = clarification_reason or (
                "ambiguous_model" if item.candidates else "unknown_model"
            )
            for candidate in item.candidates:
                if candidate not in clarification_candidates:
                    clarification_candidates.append(candidate)

    for raw_code in state.extracted_error_codes:
        cleaned = raw_code.strip()
        item = EntityResolutionItem(
            entity_type="error_code",
            original_value=raw_code,
            canonical_value=cleaned,
            match_type="exact",
            confidence=1.0,
            is_confirmed=True,
        )
        resolved.append(item)
        error_confs.append(1.0)

    updated_confidence = ConfidenceBreakdown(
        intent_confidence=state.confidence.intent_confidence,
        brand_resolution_confidence=min(brand_confs) if brand_confs else 0.0,
        model_resolution_confidence=min(model_confs) if model_confs else 0.0,
        error_code_resolution_confidence=min(error_confs) if error_confs else 0.0,
        source_selection_confidence=state.confidence.source_selection_confidence,
        evidence_sufficiency=state.confidence.evidence_sufficiency,
    )

    return {
        "resolved_entities": resolved,
        "confidence": updated_confidence,
        "requires_clarification": requires_clarification,
        "clarification_reason": clarification_reason,
        "clarification_candidates": clarification_candidates,
    }
