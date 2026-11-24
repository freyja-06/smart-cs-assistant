from app.services.orchestration.state import (
    EntityResolutionItem,
    IntentType,
    QueryState,
    QueryStrategy,
)
from app.services.query_engine.query_decomposer import decompose_query


def _entity(entity_type, value):
    return EntityResolutionItem(
        entity_type=entity_type,
        original_value=value,
        canonical_value=value,
        match_type="exact",
        confidence=1.0,
        is_confirmed=True,
    )


def _state(intent, *, strategy, secondary=None, entities=None):
    return QueryState(
        trace_id="t1",
        raw_query="q",
        normalized_query="q",
        intent=intent,
        secondary_intents=secondary or [],
        strategy=strategy,
        resolved_entities=entities or [],
    )


def test_multi_intent_same_product_splits_manual_and_warranty():
    state = _state(
        IntentType.MANUAL_USAGE,
        strategy=QueryStrategy.MULTI_SOURCE,
        secondary=[IntentType.WARRANTY],
        entities=[_entity("product_model", "HD9252/90")],
    )
    tasks = decompose_query(state)
    assert [t.sub_query_id for t in tasks] == ["Q1", "Q2"]
    assert tasks[0].intent == IntentType.MANUAL_USAGE
    assert tasks[0].product_model == "HD9252/90"
    assert tasks[1].intent == IntentType.WARRANTY
    assert tasks[1].document_types == ["warranty_policy"]
    assert tasks[1].include_general_docs is True


def test_comparison_of_two_models_isolates_each_scope():
    state = _state(
        IntentType.COMPARISON,
        strategy=QueryStrategy.MULTI_SOURCE,
        entities=[
            _entity("brand", "PHILIPS"),
            _entity("product_model", "HD9252/90"),
            _entity("product_model", "HD9270/90"),
        ],
    )
    tasks = decompose_query(state)
    assert [t.sub_query_id for t in tasks] == ["Q1", "Q2"]
    assert [t.product_model for t in tasks] == ["HD9252/90", "HD9270/90"]
    assert tasks[0].brand == tasks[1].brand == "PHILIPS"


def test_sub_query_hard_limit_is_four():
    models = [f"M{i}" for i in range(6)]
    state = _state(
        IntentType.COMPARISON,
        strategy=QueryStrategy.MULTI_SOURCE,
        entities=[_entity("product_model", model) for model in models],
    )
    assert len(decompose_query(state)) == 4
    assert len(decompose_query(state, max_sub_queries=6)) == 4


def test_single_source_keeps_one_sub_task():
    state = _state(
        IntentType.TROUBLESHOOTING,
        strategy=QueryStrategy.SINGLE_SOURCE,
        entities=[_entity("brand", "LG")],
    )
    tasks = decompose_query(state)
    assert len(tasks) == 1
    assert tasks[0].sub_query_id == "Q1"
    assert tasks[0].brand == "LG"
