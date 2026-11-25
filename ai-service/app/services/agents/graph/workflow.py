"""Deterministic Phase 4 StateGraph topology (under 150 lines)."""

from app.services.agents.graph.nodes import (
    PipelineDependencies,
    answer_synthesizer_node,
    catalog_selector_node,
    entity_resolver_node,
    evidence_validator_node,
    fallback_template_responder_node,
    hybrid_retriever_node,
    input_processor_node,
    query_analyzer_node,
    query_decomposer_node,
    template_responder_node,
)
from app.services.agents.graph.routing import decision_router, response_router
from app.services.orchestration.state import PipelineRunContext, QueryState
from langgraph.graph import END, START, StateGraph


def build_deterministic_graph(deps: PipelineDependencies):
    """Compile the single deterministic pipeline used by the agent service."""
    del deps
    graph = StateGraph(QueryState, context_schema=PipelineRunContext)

    graph.add_node("input_processor", input_processor_node)
    graph.add_node("query_analyzer", query_analyzer_node)
    graph.add_node("entity_resolver", entity_resolver_node)
    graph.add_node("query_decomposer", query_decomposer_node)
    graph.add_node("catalog_selector", catalog_selector_node)
    graph.add_node("hybrid_retriever", hybrid_retriever_node)
    graph.add_node("evidence_validator", evidence_validator_node)
    graph.add_node("template_responder", template_responder_node)
    graph.add_node("fallback_template_responder", fallback_template_responder_node)
    graph.add_node("answer_synthesizer", answer_synthesizer_node)

    graph.add_edge(START, "input_processor")
    graph.add_edge("input_processor", "query_analyzer")
    graph.add_edge("query_analyzer", "entity_resolver")
    graph.add_conditional_edges(
        "entity_resolver",
        decision_router,
        {
            "template_responder": "template_responder",
            "catalog_selector": "catalog_selector",
            "query_decomposer": "query_decomposer",
        },
    )
    graph.add_edge("query_decomposer", "catalog_selector")
    graph.add_edge("catalog_selector", "hybrid_retriever")
    graph.add_edge("hybrid_retriever", "evidence_validator")
    graph.add_conditional_edges(
        "evidence_validator",
        response_router,
        {
            "fallback_template_responder": "fallback_template_responder",
            "answer_synthesizer": "answer_synthesizer",
        },
    )
    graph.add_edge("template_responder", END)
    graph.add_edge("fallback_template_responder", END)
    graph.add_edge("answer_synthesizer", END)
    return graph.compile()
