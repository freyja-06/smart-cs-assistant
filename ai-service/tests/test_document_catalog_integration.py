import pytest

pytest.skip(
    "Replaced by deterministic pipeline tests in Phases 1-4",
    allow_module_level=True,
)
from datetime import datetime, timezone  # noqa: E402

import pytest  # noqa: E402
from app.core.dependencies import get_document_catalog_cache  # noqa: E402
from app.mcp.server import call_mcp_tool  # noqa: E402
from app.schemas.catalog import DocumentCatalogSnapshot  # noqa: E402


def source_entry(document_id: str):
    return {
        "document_id": document_id,
        "file_name": "LG_Washer_Manual.pdf",
        "normalized_file_name": "lg washer manual",
        "doc_type": "manual",
        "manufacturer": "LG",
        "brand": "LG",
        "product_model": "T2310VBTN",
        "category": "Washing Machine",
        "section_titles": ["Troubleshooting"],
        "total_chunks": 2,
        "indexed_chunks": 2,
        "status": "completed",
        "retrieval_ready": True,
    }


def published_snapshot() -> DocumentCatalogSnapshot:
    entries = [source_entry("doc-new")]
    return DocumentCatalogSnapshot.model_validate(
        {
            "version": "txid:700",
            "generated_at": datetime.now(timezone.utc),
            "total_documents": 1,
            "retrieval_ready_count": 1,
            "operational_counts": {"pending": 0, "processing": 0, "failed": 0},
            "entries": entries,
        }
    )


@pytest.mark.asyncio
async def test_published_snapshot_flows_to_context_and_metadata_discovery_without_sql():
    get_document_catalog_cache.cache_clear()
    cache = get_document_catalog_cache()
    await cache.accept(published_snapshot())

    context = await cache.get_compact_context(query="LG washer")
    result = await call_mcp_tool(
        "search_knowledge_sources",
        {"query": "LG washer", "product_model": "T2310VBTN"},
    )

    assert "Catalog version: txid:700" in context
    assert result["candidates"][0]["document_id"] == "doc-new"
    assert "content" not in result["candidates"][0]
    assert "citation" not in result["candidates"][0]
    assert "evidence" in result["message"].lower()
