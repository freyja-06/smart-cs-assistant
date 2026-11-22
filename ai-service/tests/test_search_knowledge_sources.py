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


def entry(
    document_id,
    file_name,
    *,
    model=None,
    brand="Philips",
    ready=True,
    doc_type="manual",
):
    return {
        "document_id": document_id,
        "file_name": file_name,
        "normalized_file_name": file_name.removesuffix(".pdf")
        .lower()
        .replace("_", " "),
        "doc_type": doc_type,
        "manufacturer": brand,
        "brand": brand,
        "product_model": model,
        "category": "Washing Machine",
        "section_titles": ["Troubleshooting"],
        "total_chunks": 2 if ready else 0,
        "indexed_chunks": 2 if ready else 0,
        "status": "completed",
        "retrieval_ready": ready,
    }


def snapshot(version, entries):
    return DocumentCatalogSnapshot.model_validate(
        {
            "version": version,
            "generated_at": datetime.now(timezone.utc),
            "total_documents": len(entries),
            "retrieval_ready_count": sum(item["retrieval_ready"] for item in entries),
            "operational_counts": {"pending": 0, "processing": 0, "failed": 0},
            "entries": entries,
        }
    )


@pytest.mark.asyncio
async def test_filename_and_controlled_brand_typo_return_metadata_candidates():
    get_document_catalog_cache.cache_clear()
    cache = get_document_catalog_cache()
    await cache.accept(
        snapshot("txid:500", [entry("doc-1", "Philips_Washing_Machine_Manual.pdf")])
    )

    result = await call_mcp_tool(
        "search_knowledge_sources", {"query": "philip washing machin manual"}
    )
    assert result["candidates"][0]["document_id"] == "doc-1"
    assert "content" not in result["candidates"][0]
    assert "citation" not in result["candidates"][0]


@pytest.mark.asyncio
async def test_model_matching_is_exact_and_ambiguity_requires_clarification():
    get_document_catalog_cache.cache_clear()
    cache = get_document_catalog_cache()
    await cache.accept(
        snapshot(
            "txid:501",
            [
                entry("doc-a", "Philips_Washer_A.pdf", model="ABC-100"),
                entry("doc-b", "Philips_Washer_B.pdf", model="ABC-101"),
            ],
        )
    )

    exact = await call_mcp_tool(
        "search_knowledge_sources", {"product_model": "abc-100"}
    )
    assert [candidate["document_id"] for candidate in exact["candidates"]] == ["doc-a"]

    near = await call_mcp_tool("search_knowledge_sources", {"product_model": "ABC-10X"})
    assert near["candidates"] == []

    ambiguous = await call_mcp_tool(
        "search_knowledge_sources", {"query": "Philips washing machine"}
    )
    assert len(ambiguous["candidates"]) == 2
    assert ambiguous["requires_clarification"] is True
