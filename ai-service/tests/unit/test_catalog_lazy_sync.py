from datetime import datetime, timezone

import pytest

from app.config import Settings
from app.schemas.catalog import (
    CatalogOperationalCounts,
    DocumentCatalogEntry,
    DocumentCatalogSnapshot,
)
from app.services.document_catalog import CatalogMemoryIndex
from app.services.orchestration.query_pipeline import DeterministicAgentService


def _populated_index() -> CatalogMemoryIndex:
    entry = DocumentCatalogEntry(
        document_id="doc-panasonic",
        file_name="Panasonic_CU_CS_U12BKH_8.pdf",
        normalized_file_name="panasonic cu cs u12bkh 8",
        doc_type="manual",
        manufacturer="Panasonic",
        brand="Panasonic",
        product_model="CU/CS-U12BKH-8",
        category="air_conditioner",
        total_chunks=2,
        indexed_chunks=2,
        status="completed",
        retrieval_ready=True,
    )
    snapshot = DocumentCatalogSnapshot(
        version="txid:1",
        generated_at=datetime.now(timezone.utc),
        total_documents=1,
        retrieval_ready_count=1,
        operational_counts=CatalogOperationalCounts(pending=0, processing=0, failed=0),
        entries=[entry],
    )
    return CatalogMemoryIndex.from_snapshot(snapshot)


class _Catalog:
    def __init__(self, index: CatalogMemoryIndex, populated: CatalogMemoryIndex):
        self._index = index
        self._populated = populated
        self.sync_calls = 0

    def get_memory_index(self) -> CatalogMemoryIndex:
        return self._index

    async def synchronize_from_backend(self, settings: Settings) -> bool:
        self.sync_calls += 1
        self._index = self._populated
        return True


class _Embedding:
    async def embed(self, text, **kwargs):  # pragma: no cover - injected fake
        return {"embedding": [[0.0] * 768], "model": "fake", "dimensions": 768}


class _InvokeGraph:
    def __init__(self):
        self.seen_catalog_versions: list[str | None] = []

    async def ainvoke(self, state, context=None):
        self.seen_catalog_versions.append(state.catalog_version)
        return state.model_copy(update={"final_answer": "ok", "model_used": "test"})


class _StreamGraph:
    def __init__(self):
        self.seen_catalog_versions: list[str | None] = []

    async def astream(self, state, context=None, stream_mode=None):
        self.seen_catalog_versions.append(state.catalog_version)
        yield (
            "updates",
            {
                "answer_synthesizer": state.model_copy(
                    update={"final_answer": "ok", "model_used": "test"}
                )
            },
        )


def _service(catalog: _Catalog, graph) -> DeterministicAgentService:
    service = DeterministicAgentService(
        Settings(_env_file=None),
        catalog_cache=catalog,
        embedding_service=_Embedding(),
        session_factory=lambda: None,
    )
    service._graph = graph
    return service


@pytest.mark.asyncio
async def test_invoke_syncs_catalog_before_running_graph_when_unavailable():
    catalog = _Catalog(CatalogMemoryIndex.empty(), _populated_index())
    graph = _InvokeGraph()
    service = _service(catalog, graph)

    result = await service.invoke("Cài đặt hẹn giờ cho điều hòa panasonic")

    assert result["answer"] == "ok"
    assert catalog.sync_calls == 1
    assert graph.seen_catalog_versions == ["txid:1"]


@pytest.mark.asyncio
async def test_stream_syncs_catalog_before_running_graph_when_unavailable():
    catalog = _Catalog(CatalogMemoryIndex.empty(), _populated_index())
    graph = _StreamGraph()
    service = _service(catalog, graph)

    items = [item async for item in service.stream("hướng dẫn hẹn giờ")]

    assert items
    assert catalog.sync_calls == 1
    assert graph.seen_catalog_versions == ["txid:1"]


@pytest.mark.asyncio
async def test_invoke_does_not_sync_when_catalog_is_available():
    index = _populated_index()
    catalog = _Catalog(index, index)
    graph = _InvokeGraph()
    service = _service(catalog, graph)

    await service.invoke("hướng dẫn hẹn giờ")

    assert catalog.sync_calls == 0
    assert graph.seen_catalog_versions == ["txid:1"]
