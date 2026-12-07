import asyncio
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest
from app.config import Settings
from app.core.llm_errors import LLMProviderError
from app.core.telemetry import get_current_spans, reset_current_spans
from app.schemas.catalog import (
    CatalogOperationalCounts,
    DocumentCatalogEntry,
    DocumentCatalogSnapshot,
)
from app.schemas.ticket_metadata import valid_ticket_metadata
from app.services.agents.graph.routing import decision_router, response_router
from app.services.agents.graph.workflow import build_deterministic_graph
from app.services.base import AgentStreamMetadata
from app.services.document_catalog import CatalogMemoryIndex
from app.services.orchestration.query_pipeline import DeterministicAgentService
from app.services.orchestration.state import (
    EvidenceBundle,
    EvidenceItem,
    EvidenceStatus,
    QueryState,
    QueryStrategy,
)
from langchain_core.language_models.fake_chat_models import (
    FakeListChatModel,
    GenericFakeChatModel,
)
from langchain_core.messages import AIMessageChunk


def _state(**updates):
    base = {
        "trace_id": "phase4-routing",
        "raw_query": "x",
        "strategy": QueryStrategy.SINGLE_SOURCE,
        "requires_retrieval": True,
    }
    base.update(updates)
    return QueryState(**base)


class _Catalog:
    def __init__(self, index):
        self._index = index

    def get_memory_index(self):
        return self._index


def _catalog() -> _Catalog:
    entries = [
        DocumentCatalogEntry(
            document_id="doc-pan",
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
        ),
        DocumentCatalogEntry(
            document_id="doc-philips",
            file_name="Philips_HD9252_90.pdf",
            normalized_file_name="philips hd9252 90",
            doc_type="manual",
            manufacturer="Philips",
            brand="Philips",
            product_model="HD9252/90",
            category="fryer",
            total_chunks=2,
            indexed_chunks=2,
            status="completed",
            retrieval_ready=True,
        ),
    ]
    snapshot = DocumentCatalogSnapshot(
        version="txid:1",
        generated_at=datetime.now(timezone.utc),
        total_documents=len(entries),
        retrieval_ready_count=len(entries),
        operational_counts=CatalogOperationalCounts(pending=0, processing=0, failed=0),
        entries=entries,
    )
    return _Catalog(CatalogMemoryIndex.from_snapshot(snapshot))


class _Session:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


def _session_factory():
    return _Session()


class _Embedding:
    async def embed(self, text, **kwargs):  # pragma: no cover - injected fake
        return {"embedding": [[0.0] * 768], "model": "fake", "dimensions": 768}


def _fake_service(monkeypatch, llm):
    from app.services.agents.graph import nodes

    async def fake_retrieval(requests, **kwargs):
        from app.services.retrieval.retriever import RetrievalBatchOutcome

        results = {}
        for request in requests:
            content = (
                "F04: lỗi cảm biến. Warning: unplug power before cleaning."
                if request.error_code
                else "Dải nhiệt độ làm lạnh 18-32 độ C."
            )
            results[request.sub_query_id] = [
                {
                    "chunk_id": f"chunk-{request.sub_query_id}",
                    "document_id": request.document_ids[0],
                    "chunk_index": 0,
                    "content": content,
                    "file_name": "Panasonic_CU_CS_U12BKH_8.pdf",
                    "page_number": 12,
                    "doc_type": "manual",
                    "product_model": request.product_model or "HD9252/90",
                    "rrf_score": 0.9,
                    "vector_score": 0.9,
                    "lexical_score": 0.8,
                    "exact_match_hit": bool(request.error_code),
                    "metadata": {
                        "file_name": "Panasonic_CU_CS_U12BKH_8.pdf",
                        "page_number": 12,
                        "doc_type": "manual",
                        "product_model": request.product_model or "HD9252/90",
                        "section_title": "Thông số kỹ thuật",
                    },
                }
            ]
        return RetrievalBatchOutcome(results=results)

    monkeypatch.setattr(nodes, "execute_retrieval_requests", fake_retrieval)
    service = DeterministicAgentService(
        Settings(_env_file=None),
        catalog_cache=_catalog(),
        embedding_service=_Embedding(),
        session_factory=_session_factory,
        llm_factory=lambda *args, **kwargs: llm,
    )
    return service


def test_decision_and_response_routers_are_deterministic():
    assert decision_router(_state(requires_retrieval=False)) == "template_responder"
    assert decision_router(_state(has_multiple_sub_queries=True)) == "query_decomposer"
    assert decision_router(_state()) == "catalog_selector"
    assert (
        response_router(_state(evidence_bundle=EvidenceBundle()))
        == "fallback_template_responder"
    )
    assert (
        response_router(
            _state(
                evidence_bundle=EvidenceBundle(
                    overall_status=EvidenceStatus.SUFFICIENT,
                    items=[
                        EvidenceItem(
                            evidence_id="EV-001",
                            sub_query_id="Q1",
                            document_id="doc",
                            chunk_id="chunk",
                            content="x",
                            file_name="f.pdf",
                            page_number=1,
                            document_type="manual",
                        )
                    ],
                )
            )
        )
        == "answer_synthesizer"
    )


def test_workflow_file_is_under_150_lines():
    path = Path(__file__).resolve().parents[2] / "app/services/agents/graph/workflow.py"
    assert len(path.read_text(encoding="utf-8").splitlines()) < 150


def test_workflow_topology_is_exact():
    graph = build_deterministic_graph(None)
    drawable = graph.get_graph()

    assert set(drawable.nodes) == {
        "__start__",
        "input_processor",
        "query_analyzer",
        "entity_resolver",
        "query_decomposer",
        "catalog_selector",
        "hybrid_retriever",
        "evidence_validator",
        "template_responder",
        "fallback_template_responder",
        "answer_synthesizer",
        "__end__",
    }
    assert {(edge.source, edge.target) for edge in drawable.edges} == {
        ("__start__", "input_processor"),
        ("input_processor", "query_analyzer"),
        ("query_analyzer", "entity_resolver"),
        ("entity_resolver", "template_responder"),
        ("entity_resolver", "catalog_selector"),
        ("entity_resolver", "query_decomposer"),
        ("query_decomposer", "catalog_selector"),
        ("catalog_selector", "hybrid_retriever"),
        ("hybrid_retriever", "evidence_validator"),
        ("evidence_validator", "fallback_template_responder"),
        ("evidence_validator", "answer_synthesizer"),
        ("template_responder", "__end__"),
        ("fallback_template_responder", "__end__"),
        ("answer_synthesizer", "__end__"),
    }


def test_stream_item_normalization_supports_stream_part_and_tuple():
    normalize = DeterministicAgentService._normalize_stream_item

    assert normalize({"type": "messages", "data": {"x": 1}}) == (
        "messages",
        {"x": 1},
    )
    assert normalize(("custom", {"type": "template_token"})) == (
        "custom",
        {"type": "template_token"},
    )
    assert normalize({"value": 1}) is None


@pytest.mark.anyio
async def test_invoke_runs_real_graph_contract_and_seven_spans(monkeypatch):
    model = GenericFakeChatModel(
        messages=iter(["Theo tài liệu, dải nhiệt độ là 18-32 độ C."])
    )
    service = _fake_service(monkeypatch, model)
    reset_current_spans()

    result = await service.invoke(
        message=(
            "Điều hòa Panasonic CU/CS-U12BKH-8 có dải nhiệt độ bao nhiêu "
            "và công suất tiêu thụ điện (W) là bao nhiêu?"
        )
    )

    assert set(result) >= {
        "answer",
        "model",
        "usage",
        "latency_ms",
        "citations",
        "safety_warning",
    }
    assert "18-32" in result["answer"]
    assert result["citations"][0]["file_name"] == "Panasonic_CU_CS_U12BKH_8.pdf"
    assert result["safety_warning"] is None
    spans = get_current_spans()
    assert {span["name"] for span in spans} == {
        "input_process",
        "query_analyze",
        "entity_resolve",
        "catalog_select",
        "hybrid_retrieve",
        "evidence_validate",
        "llm_synthesize",
    }


@pytest.mark.anyio
async def test_stream_yields_tokens_then_one_validated_metadata(monkeypatch):
    model = GenericFakeChatModel(messages=iter(["F04 cần kiểm tra cảm biến."]))
    service = _fake_service(monkeypatch, model)

    items = []
    async for item in service.stream(
        message="Nồi chiên Philips HD9252/90 báo lỗi F04, xử lý thế nào?"
    ):
        items.append(item)

    assert isinstance(items[-1], AgentStreamMetadata)
    assert all(isinstance(item, str) and item for item in items[:-1])
    assert "".join(items[:-1]) == "F04 cần kiểm tra cảm biến."
    events = items[-1].events
    assert valid_ticket_metadata("citationEvent", events["citation"])
    assert valid_ticket_metadata("safetyWarningEvent", events["safety_warning"])
    assert "logs" in events["mcp_tool_logs"]


@pytest.mark.anyio
async def test_stream_does_not_buffer_llm_tokens_until_node_completion(monkeypatch):
    model = FakeListChatModel(responses=["x" * 40], sleep=0.02)
    service = _fake_service(monkeypatch, model)

    started = time.perf_counter()
    first_token = None
    async for item in service.stream(
        message="Nồi chiên Philips HD9252/90 báo lỗi F04, xử lý thế nào?"
    ):
        if isinstance(item, str) and first_token is None:
            first_token = time.perf_counter() - started
    total = time.perf_counter() - started

    assert first_token is not None
    assert first_token < 0.5
    assert total > first_token + 0.3


@pytest.mark.anyio
async def test_template_stream_yields_exactly_one_metadata_even_when_empty(
    monkeypatch,
):
    service = _fake_service(monkeypatch, GenericFakeChatModel(messages=iter([])))

    items = [item async for item in service.stream(message="Xin chào")]

    assert items
    assert sum(isinstance(item, AgentStreamMetadata) for item in items) == 1
    assert isinstance(items[-1], AgentStreamMetadata)


@pytest.mark.anyio
async def test_stream_early_close_is_safe_when_finalized_in_another_context(
    monkeypatch,
):
    service = _fake_service(monkeypatch, GenericFakeChatModel(messages=iter(["x"])))

    stream = service.stream(message="Xin chào")
    assert await anext(stream)
    await stream.aclose()


@pytest.mark.anyio
async def test_extract_validated_metadata_rejects_unvalidated_values(monkeypatch):
    service = _fake_service(monkeypatch, GenericFakeChatModel(messages=iter([])))
    state = _state(
        evidence_bundle=EvidenceBundle(
            citations=[{"file_name": "x.pdf", "page_number": 0, "doc_type": "manual"}],
            safety_warning=None,
        ),
        suggested_action={"action": "create_ticket", "payload": {"subject": ""}},
    )

    assert service._extract_validated_metadata(state) == {}


@pytest.mark.anyio
async def test_stream_cancellation_closes_graph_iterator(monkeypatch):
    service = _fake_service(monkeypatch, GenericFakeChatModel(messages=iter([])))

    class SlowGraph:
        def __init__(self):
            self.closed = False

        async def astream(self, *args, **kwargs):
            try:
                yield (
                    "messages",
                    (
                        AIMessageChunk(content="x"),
                        {"langgraph_node": "answer_synthesizer"},
                    ),
                )
                await asyncio.Event().wait()
            finally:
                self.closed = True

        async def aclose(self):
            self.closed = True

    graph = SlowGraph()
    service._graph = graph

    async def consume():
        async for _ in service.stream(message="help"):
            pass

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.02)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert graph.closed is True


@pytest.mark.anyio
async def test_llm_timeout_is_normalized_to_standard_error(monkeypatch):
    class TimedOut:
        async def astream(self, messages):
            raise TimeoutError("private upstream detail")
            yield  # pragma: no cover

    service = _fake_service(monkeypatch, TimedOut())

    with pytest.raises(LLMProviderError) as exc_info:
        await service.invoke(
            message="Điều hòa Panasonic CU/CS-U12BKH-8 có dải nhiệt độ bao nhiêu?"
        )
    assert exc_info.value.code == "LLM_TIMEOUT"
    assert "private upstream detail" not in str(exc_info.value)


@pytest.mark.anyio
async def test_stream_empty_llm_output_emits_fallback_text(monkeypatch):
    class EmptyStreamLLM:
        async def astream(self, messages):
            yield AIMessageChunk(content="   ")

    service = _fake_service(monkeypatch, EmptyStreamLLM())
    items = [
        item
        async for item in service.stream(
            message="Nồi chiên Philips HD9252/90 báo lỗi F04, xử lý thế nào?"
        )
    ]

    text_chunks = [item for item in items if isinstance(item, str)]
    assert "".join(text_chunks).strip()
    assert "phiếu hỗ trợ kỹ thuật" in "".join(text_chunks)
    assert isinstance(items[-1], AgentStreamMetadata)


def test_build_deterministic_graph_compiles():
    deps = type(
        "D",
        (),
        {
            "settings": Settings(_env_file=None),
            "catalog_cache": _catalog(),
            "embedding_service": _Embedding(),
            "session_factory": _session_factory,
            "llm_factory": lambda *a, **k: GenericFakeChatModel(messages=iter([])),
        },
    )()
    graph = build_deterministic_graph(deps)
    assert graph is not None
