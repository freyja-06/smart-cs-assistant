from datetime import datetime, timezone

import pytest
from app.config import PipelineTuningSettings
from app.schemas.catalog import (
    CatalogOperationalCounts,
    DocumentCatalogEntry,
    DocumentCatalogSnapshot,
)
from app.services.catalog.source_selector import select_catalog_sources
from app.services.document_catalog import DocumentCatalogCache
from app.services.orchestration.state import IntentType, QuerySubTask


def task(**kwargs):
    return QuerySubTask(
        sub_query_id="q1", query="manual", intent=IntentType.MANUAL_USAGE, **kwargs
    )


@pytest.mark.anyio
async def test_unavailable_and_unauthorized_are_fail_closed():
    cache = DocumentCatalogCache()
    out = select_catalog_sources(task(), cache, tenant_scope="nope")
    assert out.selected_document_ids == []
    assert out.catalog_state == "unavailable"
    assert out.warnings == ["tenant_scope_denied:nope"]


@pytest.mark.anyio
async def test_brand_model_mismatch_is_empty():
    cache = DocumentCatalogCache()
    entry = DocumentCatalogEntry(
        document_id="p1",
        file_name="p.pdf",
        normalized_file_name="p",
        doc_type="manual",
        brand="Panasonic",
        manufacturer="Panasonic",
        product_model="CS-XU9BKH-8",
        category="air_conditioner",
        total_chunks=1,
        indexed_chunks=1,
        status="completed",
        retrieval_ready=True,
    )
    await cache.accept(
        DocumentCatalogSnapshot(
            version="txid:400",
            generated_at=datetime.now(timezone.utc),
            total_documents=1,
            retrieval_ready_count=1,
            operational_counts=CatalogOperationalCounts(
                pending=0, processing=0, failed=0
            ),
            entries=[entry],
        )
    )
    out = select_catalog_sources(
        task(brand="Philips", product_model="CS-XU9BKH-8"), cache
    )
    assert out.selected_document_ids == []
    assert out.warnings[0].startswith("brand_model_mismatch")


@pytest.mark.anyio
async def test_ready_sources_are_selected_and_capped():
    cache = DocumentCatalogCache()
    entries = [
        DocumentCatalogEntry(
            document_id=f"p{i}",
            file_name=f"p{i}.pdf",
            normalized_file_name=f"p{i}",
            doc_type="manual",
            brand="Philips",
            manufacturer="Philips",
            product_model=None,
            category="fryer",
            total_chunks=1,
            indexed_chunks=1,
            status="completed",
            retrieval_ready=True,
        )
        for i in range(4)
    ]
    await cache.accept(
        DocumentCatalogSnapshot(
            version="txid:401",
            generated_at=datetime.now(timezone.utc),
            total_documents=4,
            retrieval_ready_count=4,
            operational_counts=CatalogOperationalCounts(
                pending=0, processing=0, failed=0
            ),
            entries=entries,
        )
    )
    out = select_catalog_sources(
        task(brand="Philips"),
        cache,
        tuning=PipelineTuningSettings(max_selected_sources=2),
    )
    assert out.selected_document_ids == ["p0", "p1"]


def _warranty_entries():
    return [
        DocumentCatalogEntry(
            document_id="manual-panasonic",
            file_name="Manual_Panasonic_CU_CS-XU9BKH-8.pdf",
            normalized_file_name="manual panasonic cu cs-xu9bkh-8",
            doc_type="manual",
            manufacturer="Panasonic",
            brand="Panasonic",
            product_model="CU/CS-XU9BKH-8",
            category="air_conditioner",
            total_chunks=1,
            indexed_chunks=1,
            status="completed",
            retrieval_ready=True,
        ),
        DocumentCatalogEntry(
            document_id="warranty-panasonic",
            file_name="Warranty_Policy_Panasonic.pdf",
            normalized_file_name="warranty policy panasonic",
            doc_type="warranty_policy",
            manufacturer="Panasonic",
            brand="Panasonic",
            product_model=None,
            category=None,
            total_chunks=1,
            indexed_chunks=1,
            status="completed",
            retrieval_ready=True,
        ),
        DocumentCatalogEntry(
            document_id="warranty-lg",
            file_name="Warranty_Policy_LG.pdf",
            normalized_file_name="warranty policy lg",
            doc_type="warranty_policy",
            manufacturer="LG",
            brand="LG",
            product_model=None,
            category=None,
            total_chunks=1,
            indexed_chunks=1,
            status="completed",
            retrieval_ready=True,
        ),
    ]


async def _accept(cache, entries):
    await cache.accept(
        DocumentCatalogSnapshot(
            version="txid:500",
            generated_at=datetime.now(timezone.utc),
            total_documents=len(entries),
            retrieval_ready_count=len(entries),
            operational_counts=CatalogOperationalCounts(
                pending=0, processing=0, failed=0
            ),
            entries=entries,
        )
    )


@pytest.mark.anyio
async def test_model_scoped_warranty_includes_brand_general_warranty_policy():
    cache = DocumentCatalogCache()
    await _accept(cache, _warranty_entries())
    out = select_catalog_sources(
        QuerySubTask(
            sub_query_id="q1",
            query="Bảo hành Panasonic CU/CS-XU9BKH-8",
            intent=IntentType.WARRANTY,
            brand="Panasonic",
            product_model="CU/CS-XU9BKH-8",
            include_general_docs=True,
        ),
        cache,
    )
    assert out.selected_document_ids == ["warranty-panasonic"]


@pytest.mark.anyio
async def test_model_scoped_warranty_infers_brand_from_model():
    cache = DocumentCatalogCache()
    await _accept(cache, _warranty_entries())
    out = select_catalog_sources(
        QuerySubTask(
            sub_query_id="q1",
            query="Bảo hành CU/CS-XU9BKH-8",
            intent=IntentType.WARRANTY,
            brand=None,
            product_model="CU/CS-XU9BKH-8",
        ),
        cache,
    )
    assert out.selected_document_ids == ["warranty-panasonic"]
