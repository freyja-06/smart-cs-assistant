from datetime import datetime, timedelta, timezone

import pytest
from app.schemas.catalog import DocumentCatalogSnapshot
from app.services.document_catalog import (
    CatalogSnapshotCollisionError,
    CatalogSnapshotStaleError,
    DocumentCatalogCache,
)


def snapshot(version: str, *, generated_at: datetime | None = None, entries=None):
    entries = [] if entries is None else entries
    normalized_entries = [
        item.model_dump() if hasattr(item, "model_dump") else item for item in entries
    ]
    return DocumentCatalogSnapshot.model_validate(
        {
            "version": version,
            "generated_at": generated_at or datetime.now(timezone.utc),
            "total_documents": len(normalized_entries),
            "retrieval_ready_count": sum(
                item["retrieval_ready"] for item in normalized_entries
            ),
            "operational_counts": {"pending": 0, "processing": 0, "failed": 0},
            "entries": normalized_entries,
        }
    )


@pytest.mark.asyncio
async def test_cache_accepts_newer_snapshot_and_rejects_stale_without_mutation():
    cache = DocumentCatalogCache(freshness_ttl_seconds=60)
    current = snapshot(
        "txid:10",
        entries=[
            {
                "document_id": "doc-1",
                "file_name": "manual.pdf",
                "normalized_file_name": "manual",
                "doc_type": "manual",
                "manufacturer": None,
                "brand": None,
                "product_model": None,
                "category": None,
                "section_titles": [],
                "total_chunks": 1,
                "indexed_chunks": 1,
                "status": "completed",
                "retrieval_ready": True,
            }
        ],
    )
    older = snapshot("txid:9", entries=current.entries)

    assert (await cache.accept(current)).status == "applied"
    with pytest.raises(CatalogSnapshotStaleError):
        await cache.accept(older)

    cached = await cache.get_catalog()
    assert cached == current
    cached.entries.clear()
    assert len((await cache.get_catalog()).entries) == 1
    assert await cache.get_state() == "fresh"


@pytest.mark.asyncio
async def test_equal_content_is_idempotent_and_equal_different_content_is_collision():
    cache = DocumentCatalogCache(freshness_ttl_seconds=60)
    current = snapshot("txid:10")

    assert (await cache.accept(current)).status == "applied"
    assert (
        await cache.accept(current.model_copy(deep=True))
    ).status == "already_applied"

    different = snapshot(
        "txid:10", generated_at=current.generated_at + timedelta(seconds=1)
    )
    with pytest.raises(CatalogSnapshotCollisionError):
        await cache.accept(different)
    assert await cache.get_catalog() == current


@pytest.mark.asyncio
async def test_unavailable_empty_and_stale_states_are_distinct():
    cache = DocumentCatalogCache(freshness_ttl_seconds=1)
    assert await cache.get_state() == "unavailable"

    await cache.accept(snapshot("txid:1"))
    assert await cache.get_state() == "empty"

    await cache.accept(
        snapshot(
            "txid:2", generated_at=datetime.now(timezone.utc) - timedelta(seconds=5)
        )
    )
    assert await cache.get_state() == "stale"


def test_invalid_readiness_is_rejected_by_schema():
    with pytest.raises(ValueError):
        DocumentCatalogSnapshot.model_validate(
            {
                "version": "txid:1",
                "generated_at": datetime.now(timezone.utc),
                "total_documents": 1,
                "retrieval_ready_count": 1,
                "operational_counts": {"pending": 0, "processing": 0, "failed": 0},
                "entries": [
                    {
                        "document_id": "doc-1",
                        "file_name": "manual.pdf",
                        "normalized_file_name": "manual",
                        "doc_type": "manual",
                        "manufacturer": None,
                        "brand": None,
                        "product_model": None,
                        "category": None,
                        "section_titles": [],
                        "total_chunks": 0,
                        "indexed_chunks": 0,
                        "status": "completed",
                        "retrieval_ready": True,
                    }
                ],
            }
        )
