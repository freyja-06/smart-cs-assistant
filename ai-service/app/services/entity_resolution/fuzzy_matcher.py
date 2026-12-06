"""Entity-specific fuzzy matching with rapidfuzz and difflib fallback."""

from difflib import SequenceMatcher
from typing import Literal

from app.services.document_catalog import CatalogMemoryIndex
from app.services.orchestration.state import EntityResolutionItem

try:
    from rapidfuzz import fuzz as _rf_fuzz
except ImportError:  # pragma: no cover - fallback when rapidfuzz is not installed
    _rf_fuzz = None


def _brand_similarity(query: str, candidate: str) -> float:
    q = query.casefold()
    c = candidate.casefold()
    if _rf_fuzz is not None:
        return float(_rf_fuzz.ratio(q, c)) / 100.0
    return SequenceMatcher(None, q, c).ratio()


def _model_similarity(query: str, candidate: str) -> float:
    q = query.casefold()
    c = candidate.casefold()
    prefix_score = 0.90 if len(q) >= 3 and c.startswith(q) else 0.0
    if _rf_fuzz is not None:
        wratio = float(_rf_fuzz.WRatio(q, c)) / 100.0
        return max(wratio, prefix_score)
    return max(SequenceMatcher(None, q, c).ratio(), prefix_score)


def search_fuzzy_candidates(
    entity_type: Literal["brand", "product_model"],
    raw_value: str,
    index: CatalogMemoryIndex,
    *,
    brand_auto_threshold: float,
    brand_ambiguity_margin: float,
    model_candidate_threshold: float,
) -> EntityResolutionItem:
    """Score fuzzy candidates with strict separate policies for brand vs model."""
    cleaned = raw_value.strip()
    if not cleaned:
        return EntityResolutionItem(
            entity_type=entity_type,
            original_value=raw_value,
            match_type="none",
            confidence=0.0,
            is_confirmed=False,
        )

    if entity_type == "brand":
        pool = sorted(index.brands_set)
        scored = sorted(
            ((item, _brand_similarity(cleaned, item)) for item in pool),
            key=lambda x: x[1],
            reverse=True,
        )
        if not scored:
            return EntityResolutionItem(
                entity_type="brand",
                original_value=raw_value,
                match_type="none",
                confidence=0.0,
                is_confirmed=False,
            )

        top_name, top_score = scored[0]
        second_score = scored[1][1] if len(scored) > 1 else 0.0
        margin = top_score - second_score

        if top_score >= brand_auto_threshold and margin >= brand_ambiguity_margin:
            return EntityResolutionItem(
                entity_type="brand",
                original_value=raw_value,
                canonical_value=top_name,
                match_type="fuzzy",
                confidence=round(top_score, 4),
                is_confirmed=True,
            )

        candidates = [
            name
            for name, score in scored
            if score >= max(0.70, brand_auto_threshold - 0.15)
        ][:3]
        return EntityResolutionItem(
            entity_type="brand",
            original_value=raw_value,
            canonical_value=None,
            match_type="fuzzy" if candidates else "none",
            confidence=round(top_score, 4),
            is_confirmed=False,
            candidates=candidates,
        )

    pool = sorted(index.models_set)
    scored = sorted(
        ((item, _model_similarity(cleaned, item)) for item in pool),
        key=lambda x: x[1],
        reverse=True,
    )
    candidates = [name for name, score in scored if score >= model_candidate_threshold][
        :5
    ]
    top_score = scored[0][1] if scored else 0.0
    return EntityResolutionItem(
        entity_type="product_model",
        original_value=raw_value,
        canonical_value=None,
        match_type="fuzzy" if candidates else "none",
        confidence=round(top_score, 4),
        is_confirmed=False,
        candidates=candidates,
    )
