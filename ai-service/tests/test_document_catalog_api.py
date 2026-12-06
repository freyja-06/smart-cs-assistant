from datetime import datetime, timezone

from app.config import get_settings
from app.core.dependencies import get_document_catalog_cache
from app.main import app
from fastapi.testclient import TestClient


def payload(version: str = "txid:10"):
    return {
        "version": version,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_documents": 0,
        "retrieval_ready_count": 0,
        "operational_counts": {"pending": 0, "processing": 0, "failed": 0},
        "entries": [],
    }


def test_catalog_endpoint_requires_internal_authentication(monkeypatch):
    monkeypatch.setenv("TICKET_DISPATCH_SECRET", "catalog-secret")
    get_settings.cache_clear()
    get_document_catalog_cache.cache_clear()
    client = TestClient(app)
    response = client.put("/api/v1/internal/document-catalog", json=payload())
    assert response.status_code == 401


def test_valid_snapshot_is_accepted_and_equal_retry_is_idempotent(monkeypatch):
    monkeypatch.setenv("TICKET_DISPATCH_SECRET", "catalog-secret")
    client = TestClient(app)
    headers = {"Authorization": "Bearer catalog-secret"}

    body = payload()
    first = client.put("/api/v1/internal/document-catalog", json=body, headers=headers)
    second = client.put("/api/v1/internal/document-catalog", json=body, headers=headers)

    assert first.status_code == 200
    assert first.json()["status"] == "applied"
    assert second.status_code == 200
    assert second.json()["status"] == "already_applied"


def test_stale_snapshot_is_rejected_without_replacing_cache(monkeypatch):
    monkeypatch.setenv("TICKET_DISPATCH_SECRET", "catalog-secret")
    client = TestClient(app)
    headers = {"Authorization": "Bearer catalog-secret"}

    newer = client.put(
        "/api/v1/internal/document-catalog", json=payload("txid:30"), headers=headers
    )
    older = client.put(
        "/api/v1/internal/document-catalog", json=payload("txid:20"), headers=headers
    )

    assert newer.status_code == 200
    assert older.status_code == 409
