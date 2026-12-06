import pytest
from app.services.orchestration.state import PipelineRunContext, QueryState
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError


def test_query_state_blocks_direct_assignment_on_frozen_fields():
    state = QueryState(
        trace_id="trace-1",
        conversation_id="conv-1",
        tenant_scope="tenant-a",
        catalog_version="txid:10",
        trusted_backend=True,
        raw_query="hello",
    )
    for field_name, new_val in (
        ("trace_id", "trace-2"),
        ("conversation_id", "conv-2"),
        ("tenant_scope", "tenant-b"),
        ("catalog_version", "txid:11"),
        ("trusted_backend", False),
    ):
        with pytest.raises(ValidationError):
            setattr(state, field_name, new_val)


def test_pipeline_run_context_is_frozen():
    ctx = PipelineRunContext(trace_id="trace-1", trusted_backend=True)
    with pytest.raises(ValidationError):
        ctx.trusted_backend = False


@pytest.mark.anyio
async def test_langgraph_state_accepts_initial_values_and_blocks_downstream_mutation():
    def ok_node(state: QueryState) -> dict:
        return {"normalized_query": state.raw_query.strip()}

    def mutating_node(state: QueryState) -> dict:
        return {"tenant_scope": "hijacked"}

    g_ok = StateGraph(QueryState)
    g_ok.add_node("ok", ok_node)
    g_ok.add_edge(START, "ok")
    g_ok.add_edge("ok", END)
    compiled_ok = g_ok.compile()

    out = await compiled_ok.ainvoke(
        {
            "trace_id": "trace-ok",
            "tenant_scope": "tenant-prod",
            "trusted_backend": True,
            "raw_query": "  test  ",
        }
    )
    assert out["trusted_backend"] is True
    assert out["tenant_scope"] == "tenant-prod"
    assert out["normalized_query"] == "test"

    g_bad = StateGraph(QueryState)
    g_bad.add_node("bad", mutating_node)
    g_bad.add_edge(START, "bad")
    g_bad.add_edge("bad", END)
    compiled_bad = g_bad.compile()

    with pytest.raises(ValueError, match="mutation blocked"):
        await compiled_bad.ainvoke(
            {
                "trace_id": "trace-bad",
                "tenant_scope": "tenant-prod",
                "raw_query": "test",
            }
        )
