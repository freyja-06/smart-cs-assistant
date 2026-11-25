"""Catalog context contracts used by the deterministic pipeline."""

from datetime import datetime, timezone

import pytest
from app.schemas.catalog import DocumentCatalogSnapshot
from app.services.document_catalog import DocumentCatalogCache


def _snapshot(entries):
    return DocumentCatalogSnapshot.model_validate(
        {
            "version": "txid:100",
            "generated_at": datetime.now(timezone.utc),
            "total_documents": len(entries),
            "retrieval_ready_count": sum(item["retrieval_ready"] for item in entries),
            "operational_counts": {"pending": 0, "processing": 0, "failed": 0},
            "entries": entries,
        }
    )


def _entry(index: int):
    return {
        "document_id": f"doc-{index}",
        "file_name": f"Philips_Washer_{index}.pdf",
        "normalized_file_name": f"philips washer {index}",
        "doc_type": "manual",
        "manufacturer": "Philips",
        "brand": "Philips",
        "product_model": None,
        "category": "Washing Machine",
        "section_titles": ["Troubleshooting"],
        "total_chunks": 2,
        "indexed_chunks": 2,
        "status": "completed",
        "retrieval_ready": True,
    }


@pytest.mark.anyio
async def test_small_catalog_context_is_delimited_metadata_only():
    cache = DocumentCatalogCache()
    await cache.accept(_snapshot([_entry(1)]))

    context = await cache.get_full_context()

    assert "<document_catalog_context>" in context
    assert "Catalog version: txid:100" in context
    assert "metadata only" in context
    assert "not technical or policy evidence" in context
    assert "Philips_Washer_1.pdf" in context
    assert "Normalized filename: philips washer 1" in context
    assert "Manufacturer: Philips" in context
    assert "Total chunks: 2" in context
    assert "Indexed chunks: 2" in context
    assert "Status: completed" in context


@pytest.mark.anyio
async def test_large_catalog_context_is_bounded_but_cache_is_complete():
    cache = DocumentCatalogCache()
    await cache.accept(_snapshot([_entry(index) for index in range(100)]))

    context = await cache.get_compact_context(max_entries=3, max_chars=1500)

    assert len(context) <= 1500
    assert context.count("Document ID:") <= 3
    assert "complete corpus is available" in context.casefold()
    assert len((await cache.get_catalog()).entries) == 100


@pytest.mark.anyio
async def test_unavailable_catalog_state_is_not_rendered_as_empty_corpus():
    cache = DocumentCatalogCache()

    context = await cache.get_compact_context()

    assert "Catalog state: unavailable" in context
    assert "Do not claim that the knowledge corpus is empty" in context
