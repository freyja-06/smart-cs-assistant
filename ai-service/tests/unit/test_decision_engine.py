from app.services.orchestration.decision_engine import decide_strategy
from app.services.orchestration.state import IntentType, QueryState, QueryStrategy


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
