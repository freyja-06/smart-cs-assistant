from app.services.orchestration.decision_engine import decide_strategy
from app.services.orchestration.state import (
    EntityResolutionItem,
    IntentType,
    QueryState,
    QueryStrategy,
)


def state(**updates):
    base = QueryState(trace_id="decision", raw_query="x")
    return base.model_copy(update=updates)


def test_invalid_input_precedes_injection():
    result = decide_strategy(state(input_status="empty", is_prompt_injection=True))
    assert result.strategy == QueryStrategy.REJECT_INVALID_INPUT


def test_greeting_without_entity_is_direct():
    assert (
        decide_strategy(state(intent=IntentType.GREETING)).strategy
        == QueryStrategy.DIRECT_RESPONSE
    )


def test_unknown_is_fallback():
    assert (
        decide_strategy(state(intent=IntentType.UNKNOWN)).strategy
        == QueryStrategy.FALLBACK
    )


def test_action_without_context_clarifies():
    assert (
        decide_strategy(state(intent=IntentType.ACTION_REQUEST)).strategy
        == QueryStrategy.CLARIFICATION
    )


def test_unresolved_extracted_brand_warranty_clarifies():
    unresolved = EntityResolutionItem(
        entity_type="brand",
        original_value="Toshiba",
        canonical_value=None,
        match_type="none",
        confidence=0.0,
        is_confirmed=False,
    )
    result = decide_strategy(
        state(
            intent=IntentType.WARRANTY,
            extracted_brands=["Toshiba"],
            resolved_entities=[unresolved],
        )
    )
    assert result.strategy == QueryStrategy.CLARIFICATION
    assert result.requires_retrieval is False


def test_confirmed_brand_warranty_still_retrieves():
    confirmed = EntityResolutionItem(
        entity_type="brand",
        original_value="LG",
        canonical_value="LG",
        match_type="exact",
        confidence=1.0,
        is_confirmed=True,
    )
    result = decide_strategy(
        state(
            intent=IntentType.WARRANTY,
            extracted_brands=["LG"],
            resolved_entities=[confirmed],
        )
    )
    assert result.strategy == QueryStrategy.SINGLE_SOURCE
    assert result.requires_retrieval is True
