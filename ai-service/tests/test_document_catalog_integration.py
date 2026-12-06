"""Catalog snapshot integration with deterministic source selection."""

from datetime import datetime, timezone

import pytest
from app.config import PipelineTuningSettings
from app.schemas.catalog import DocumentCatalogSnapshot
from app.services.catalog.source_selector import select_catalog_sources
from app.services.document_catalog import DocumentCatalogCache
from app.services.orchestration.state import IntentType, QuerySubTask


def _snapshot() -> DocumentCatalogSnapshot:
    return DocumentCatalogSnapshot.model_validate(
        {
            "version": "txid:700",
            "generated_at": datetime.now(timezone.utc),
            "total_documents": 1,
            "retrieval_ready_count": 1,
            "operational_counts": {"pending": 0, "processing": 0, "failed": 0},
            "entries": [
                {
                    "document_id": "doc-new",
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
            ],
        }
    )


@pytest.mark.anyio
async def test_published_snapshot_flows_to_deterministic_source_selection():
    cache = DocumentCatalogCache()
    await cache.accept(_snapshot())

    task = QuerySubTask(
        sub_query_id="Q1",
        query="Máy giặt LG T2310VBTN báo lỗi IE",
        intent=IntentType.ERROR_CODE_LOOKUP,
        document_types=["manual"],
        brand="LG",
        product_model="T2310VBTN",
        error_code="IE",
    )
    outcome = select_catalog_sources(
        task,
        cache,
        tenant_scope="default",
        tuning=PipelineTuningSettings(),
    )

    assert outcome.catalog_state == "populated"
    assert outcome.selected_document_ids == ["doc-new"]
    assert outcome.source_selection_confidence > 0
    assert outcome.matched_doc_types == ["manual"]


@pytest.mark.anyio
async def test_published_snapshot_is_visible_without_sql_and_keeps_catalog_version():
    cache = DocumentCatalogCache()
    await cache.accept(_snapshot())

    snapshot = await cache.get_catalog()

    assert snapshot is not None
    assert snapshot.version == "txid:700"
    assert cache.get_memory_index().version == "txid:700"
    assert cache.get_memory_index().entries_by_model["t2310vbtn"][0].document_id == (
        "doc-new"
    )
