import re
from difflib import SequenceMatcher

from app.core.dependencies import get_document_catalog_cache
from app.mcp.tools.brands import normalize_brand
from app.schemas.catalog import DocumentCatalogEntry
from pydantic import BaseModel, Field


class SearchKnowledgeSourcesInput(BaseModel):
    query: str | None = None
    brand: str | None = None
    manufacturer: str | None = None
    product_model: str | None = None
    doc_type: str | None = None
    category: str | None = None
    file_name: str | None = None
    section_title: str | None = None
    limit: int = Field(default=5, ge=1, le=20)


class KnowledgeSourceCandidate(BaseModel):
    document_id: str
    file_name: str
    normalized_file_name: str
    doc_type: str
    manufacturer: str | None
    brand: str | None
    product_model: str | None
    category: str | None
    section_titles: list[str]
    total_chunks: int
    indexed_chunks: int
    status: str
    retrieval_ready: bool
    match_fields: list[str]
    match_score: float


class KnowledgeSourceSearchResult(BaseModel):
    catalog_state: str
    candidates: list[KnowledgeSourceCandidate]
    requires_clarification: bool
    message: str


def _normalized(value: str | None) -> str:
    return re.sub(r"[^\w]+", " ", (value or "").casefold(), flags=re.UNICODE).strip()


def _tokens(value: str | None) -> set[str]:
    return {token for token in _normalized(value).split() if token}


def _matches_exact(value: str | None, requested: str | None) -> bool:
    return requested is None or (value or "").casefold() == requested.casefold()


def _candidate(
    entry: DocumentCatalogEntry, query: str | None
) -> KnowledgeSourceCandidate:
    normalized_query = _normalized(query)
    normalized_file = _normalized(entry.file_name)
    query_tokens = _tokens(query)
    matched: list[str] = []
    score = 0.0
    if normalized_query and normalized_query in normalized_file:
        matched.append("file_name")
        score += 1.0
    elif query_tokens:
        token_matches = sum(token in normalized_file for token in query_tokens)
        if token_matches:
            matched.append("file_name")
            score += token_matches / len(query_tokens)
        score += SequenceMatcher(None, normalized_query, normalized_file).ratio() * 0.25
    if (
        query
        and normalize_brand(query)
        and (entry.brand or "").casefold() == normalize_brand(query).casefold()
    ):
        matched.append("brand")
        score += 0.8
    return KnowledgeSourceCandidate(
        document_id=entry.document_id,
        file_name=entry.file_name,
        normalized_file_name=entry.normalized_file_name,
        doc_type=entry.doc_type,
        manufacturer=entry.manufacturer,
        brand=entry.brand,
        product_model=entry.product_model,
        category=entry.category,
        section_titles=entry.section_titles,
        total_chunks=entry.total_chunks,
        indexed_chunks=entry.indexed_chunks,
        status=entry.status,
        retrieval_ready=entry.retrieval_ready,
        match_fields=list(dict.fromkeys(matched)),
        match_score=round(score, 4),
    )


def _matches_filters(
    entry: DocumentCatalogEntry,
    arguments: SearchKnowledgeSourcesInput,
    requested_brand: str,
    requested_query_brand: str | None,
) -> bool:
    if not entry.retrieval_ready:
        return False
    if arguments.product_model and not _matches_exact(
        entry.product_model, arguments.product_model
    ):
        return False
    if requested_brand and (entry.brand or "").casefold() != requested_brand.casefold():
        return False
    if (
        requested_query_brand
        and (entry.brand or "").casefold() != requested_query_brand.casefold()
    ):
        return False
    if (
        arguments.manufacturer
        and (entry.manufacturer or "").casefold() != arguments.manufacturer.casefold()
    ):
        return False
    if (
        arguments.doc_type
        and entry.doc_type.casefold() != arguments.doc_type.casefold()
    ):
        return False
    if (
        arguments.category
        and (entry.category or "").casefold() != arguments.category.casefold()
    ):
        return False
    if arguments.file_name and _normalized(arguments.file_name) not in _normalized(
        entry.file_name
    ):
        return False
    if arguments.section_title and not any(
        _normalized(arguments.section_title) in _normalized(section)
        for section in entry.section_titles
    ):
        return False
    return True


async def search_knowledge_sources(
    arguments: SearchKnowledgeSourcesInput,
) -> KnowledgeSourceSearchResult:
    cache = get_document_catalog_cache()
    catalog = await cache.get_catalog()
    state = await cache.get_state()
    if catalog is None:
        return KnowledgeSourceSearchResult(
            catalog_state=state,
            candidates=[],
            requires_clarification=False,
            message="Knowledge source catalog is unavailable; do not treat this as an empty corpus.",
        )

    requested_brand = normalize_brand(arguments.brand or "") or (arguments.brand or "")
    requested_query_brand = normalize_brand(arguments.query or "")
    candidates = [
        _candidate(entry, arguments.query or arguments.file_name)
        for entry in catalog.entries
        if _matches_filters(entry, arguments, requested_brand, requested_query_brand)
    ]
    candidates.sort(
        key=lambda candidate: (-candidate.match_score, candidate.file_name.casefold())
    )
    candidates = candidates[: arguments.limit]
    multiple = len(candidates) > 1
    return KnowledgeSourceSearchResult(
        catalog_state=state,
        candidates=candidates,
        requires_clarification=multiple,
        message=(
            "Multiple knowledge sources match; ask the customer to clarify the document or model."
            if multiple
            else "Metadata only; invoke an evidence retrieval tool before answering."
        ),
    )
