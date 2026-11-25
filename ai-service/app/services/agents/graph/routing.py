"""Conditional edge functions for the deterministic Phase 4 graph."""

from typing import Literal

from app.services.orchestration.state import (
    EvidenceStatus,
    QueryState,
    QueryStrategy,
)


def decision_router(
    state: QueryState,
) -> Literal["template_responder", "catalog_selector", "query_decomposer"]:
    if not state.requires_retrieval:
        return "template_responder"
    if state.has_multiple_sub_queries or state.strategy == QueryStrategy.MULTI_SOURCE:
        return "query_decomposer"
    return "catalog_selector"


def response_router(
    state: QueryState,
) -> Literal["fallback_template_responder", "answer_synthesizer"]:
    bundle = state.evidence_bundle
    if (
        bundle is None
        or bundle.overall_status == EvidenceStatus.NOT_FOUND
        or not bundle.items
    ):
        return "fallback_template_responder"
    return "answer_synthesizer"
