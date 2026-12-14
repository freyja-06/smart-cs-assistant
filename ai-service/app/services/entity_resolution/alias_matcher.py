"""Verified alias resolution for brands and explicit product-model aliases."""

import re
from typing import Literal

from app.services.document_catalog import CatalogMemoryIndex
from app.services.orchestration.state import EntityResolutionItem
from app.services.query_engine.query_normalizer import strip_vietnamese_diacritics

DEFAULT_BRAND_ALIASES: dict[str, str] = {
    "asus": "ASUS",
    "lg": "LG",
    "panasonic": "Panasonic",
    "pana": "Panasonic",
    "philips": "Philips",
    "philip": "Philips",
    "phillips": "Philips",
    "samsung": "Samsung",
}
DEFAULT_MODEL_ALIASES: dict[str, str] = {}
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
_ALL_BRANDS_MARKERS_FOLDED: tuple[str, ...] = tuple(
    strip_vietnamese_diacritics(marker) for marker in ALL_BRANDS_MARKERS
)


def normalize_brand(
    query: str, catalog_index: CatalogMemoryIndex | None = None
) -> str | None:
    if catalog_index is not None and catalog_index.brands_casefold_map:
        sorted_brands = sorted(
            catalog_index.brands_casefold_map.values(),
            key=lambda brand: (-len(brand), brand.casefold()),
        )
        for canonical in sorted_brands:
            parts = [
                part for part in re.split(r"[\s-]+", canonical.strip()) if part.strip()
            ]
            if not parts:
                continue
            escaped = r"[\s-]*".join(re.escape(part) for part in parts)
            if re.search(
                rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])",
                query,
                flags=re.IGNORECASE | re.UNICODE,
            ):
                return canonical
    for token in re.findall(r"[^\W_]+", query.casefold(), flags=re.UNICODE):
        if token in DEFAULT_BRAND_ALIASES:
            return DEFAULT_BRAND_ALIASES[token]
    return None


def is_all_brands_query(
    query: str, catalog_index: CatalogMemoryIndex | None = None
) -> bool:
    normalized = " ".join(query.casefold().split())
    folded = strip_vietnamese_diacritics(normalized)
    markers = (*ALL_BRANDS_MARKERS, *_ALL_BRANDS_MARKERS_FOLDED)
    if not any(marker in normalized or marker in folded for marker in markers):
        return False
    brand = normalize_brand(query, catalog_index=catalog_index) or normalize_brand(
        folded, catalog_index=catalog_index
    )
    if brand and not any(
        marker in normalized or marker in folded
        for marker in ("tất cả", "mọi", "tat ca", "moi")
    ):
        return False
    return True


def match_verified_alias(
    entity_type: Literal["brand", "product_model"],
    raw_value: str,
    index: CatalogMemoryIndex,
) -> EntityResolutionItem | None:
    """Resolve verified 1-to-1 alias only when target exists in catalog index."""
    key = raw_value.strip().casefold()
    if not key:
        return None

    if entity_type == "brand":
        alias_target = DEFAULT_BRAND_ALIASES.get(key)
        if not alias_target:
            return None
        canonical = index.brands_casefold_map.get(alias_target.casefold())
        if canonical:
            return EntityResolutionItem(
                entity_type="brand",
                original_value=raw_value,
                canonical_value=canonical,
                match_type="alias",
                confidence=0.95,
                is_confirmed=True,
            )
        return None

    alias_model = DEFAULT_MODEL_ALIASES.get(key)
    if alias_model:
        canonical = index.models_casefold_map.get(alias_model.casefold())
        if canonical:
            return EntityResolutionItem(
                entity_type="product_model",
                original_value=raw_value,
                canonical_value=canonical,
                match_type="alias",
                confidence=0.95,
                is_confirmed=True,
            )
    return None
