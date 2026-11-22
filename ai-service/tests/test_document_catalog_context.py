import pytest

pytest.skip(
    "Replaced by deterministic pipeline tests in Phases 1-4",
    allow_module_level=True,
)
from datetime import datetime, timezone  # noqa: E402

import pytest  # noqa: E402
from app.schemas.catalog import DocumentCatalogSnapshot  # noqa: E402
from app.services.agents.graph.workflow import _build_system_instruction  # noqa: E402
from app.services.agents.h_agent import HAgentService  # noqa: E402
from app.services.document_catalog import DocumentCatalogCache  # noqa: E402


def snapshot(entries):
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


def entry(index: int):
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


@pytest.mark.asyncio
async def test_small_catalog_context_is_delimited_and_metadata_only():
    cache = DocumentCatalogCache()
    await cache.accept(snapshot([entry(1)]))

    context = await cache.get_full_context()
    system = _build_system_instruction(catalog_context=context)

    assert system.index("<document_catalog_context>") > 0
    assert "Catalog version: txid:100" in system
    assert "metadata only" in system
    assert "not technical or policy evidence" in system
    assert "Philips_Washer_1.pdf" in system
    assert "Normalized filename: philips washer 1" in system
    assert "Manufacturer: Philips" in system
    assert "Total chunks: 2" in system
    assert "Indexed chunks: 2" in system
    assert "Status: completed" in system


@pytest.mark.asyncio
async def test_large_catalog_context_is_bounded_and_discovery_is_complete_cache():
    cache = DocumentCatalogCache()
    await cache.accept(snapshot([entry(index) for index in range(100)]))

    context = await cache.get_compact_context(max_entries=3, max_chars=1500)
    assert len(context) <= 1500
    assert context.count("Document ID:") <= 3
    assert "complete corpus is available through search_knowledge_sources" in context

    assert await cache.get_catalog() is not None
    assert len((await cache.get_catalog()).entries) == 100


@pytest.mark.asyncio
async def test_unavailable_state_is_not_rendered_as_empty():
    cache = DocumentCatalogCache()
    context = await cache.get_compact_context()
    assert "Catalog state: unavailable" in context
    assert "Do not claim that the knowledge corpus is empty" in context


@pytest.mark.asyncio
async def test_agent_reads_catalog_once_and_passes_it_to_graph_metadata():
    class Settings:
        document_catalog_context_max_entries = 10
        document_catalog_context_max_chars = 2000

    class Cache:
        def __init__(self):
            self.calls = 0

        async def get_full_context(self):
            self.calls += 1
            return "<document_catalog_context>cached</document_catalog_context>"

        async def get_catalog(self):
            return None

        async def get_state(self):
            return "unavailable"

    class Graph:
        async def ainvoke(self, state):
            assert state["metadata"]["catalog_context"].endswith(
                "cached</document_catalog_context>"
            )
            return {
                "response": "ok",
                "model": "test",
                "metadata": {"usage": None, "stream_chunks": ["ok"], "events": {}},
            }

    service = object.__new__(HAgentService)
    service.settings = Settings()
    service.catalog_cache = Cache()
    service.graph = Graph()

    result = await service.invoke("Where is the manual?")
    assert result["answer"] == "ok"
    assert service.catalog_cache.calls == 1
