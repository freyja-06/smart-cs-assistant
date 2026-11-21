from app.config import Settings, get_settings
from app.core.dependencies import get_document_catalog_cache
from app.core.service_auth import matches_bearer
from app.schemas.catalog import DocumentCatalogSnapshot
from app.services.document_catalog import (
    CatalogSnapshotCollisionError,
    CatalogSnapshotStaleError,
    DocumentCatalogCache,
)
from fastapi import APIRouter, Depends, HTTPException, Request

router = APIRouter(include_in_schema=False)


@router.put("/api/v1/internal/document-catalog")
async def replace_document_catalog(
    request: Request,
    snapshot: DocumentCatalogSnapshot,
    settings: Settings = Depends(get_settings),
    cache: DocumentCatalogCache = Depends(get_document_catalog_cache),
) -> dict[str, str]:
    secret = settings.ticket_dispatch_secret.get_secret_value()
    if not matches_bearer(request.headers.get("Authorization", ""), secret):
        raise HTTPException(401, "Unauthorized document catalog publication")

    try:
        result = await cache.accept(snapshot)
        return {"status": result.status, "version": result.version}
    except CatalogSnapshotStaleError as exc:
        raise HTTPException(409, "Stale document catalog snapshot") from exc
    except CatalogSnapshotCollisionError as exc:
        raise HTTPException(409, "Document catalog version collision") from exc
