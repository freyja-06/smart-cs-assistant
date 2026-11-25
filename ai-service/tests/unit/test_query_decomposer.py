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


def test_comparison_of_two_brands_with_warranty_isolates_warranty_tasks():
    state = _state(
        IntentType.COMPARISON,
        strategy=QueryStrategy.MULTI_SOURCE,
        secondary=[IntentType.WARRANTY],
        entities=[_entity("brand", "LG"), _entity("brand", "Panasonic")],
    )
    tasks = decompose_query(state)
    assert [task.brand for task in tasks] == ["LG", "Panasonic"]
    assert all(task.intent == IntentType.WARRANTY for task in tasks)
    assert all(task.include_general_docs for task in tasks)
    assert all(task.document_types == ["warranty_policy"] for task in tasks)


def test_warranty_primary_with_comparison_secondary_splits_brands():
    state = _state(
        IntentType.WARRANTY,
        strategy=QueryStrategy.MULTI_SOURCE,
        secondary=[IntentType.COMPARISON],
        entities=[_entity("brand", "LG"), _entity("brand", "Panasonic")],
    )
    tasks = decompose_query(state)
    assert [t.brand for t in tasks] == ["LG", "Panasonic"]
    assert all(t.intent == IntentType.WARRANTY for t in tasks)


def test_model_comparison_entities_are_isolated():
    state = _state(
        IntentType.COMPARISON,
        strategy=QueryStrategy.MULTI_SOURCE,
        entities=[_entity("product_model", "M1"), _entity("product_model", "M2")],
    )
    tasks = decompose_query(state)
    assert [[e.canonical_value for e in t.entities] for t in tasks] == [["M1"], ["M2"]]


def test_explicit_warranty_doc_type_does_not_restrict_technical_task():
    state = _state(
        IntentType.TROUBLESHOOTING,
        strategy=QueryStrategy.MULTI_SOURCE,
        secondary=[IntentType.WARRANTY],
    )
    state.extracted_doc_types = ["warranty_policy"]
    tasks = decompose_query(state)
    assert "warranty_policy" not in tasks[0].document_types
    assert tasks[1].document_types == ["warranty_policy"]


def test_specification_dimensions_union_with_spec_doc_types():
    state = _state(
        IntentType.SPECIFICATION,
        strategy=QueryStrategy.SINGLE_SOURCE,
        entities=[_entity("product_model", "F2515SNTG")],
    )
    state.extracted_doc_types = ["dimensions"]
    tasks = decompose_query(state)
    assert set(tasks[0].document_types) == {
        "catalog",
        "dimensions",
        "manual",
        "guide",
    }


def test_warranty_primary_comparison_routes_multi_source():
    from app.services.orchestration.decision_engine import decide_strategy

    state = _state(
        IntentType.WARRANTY,
        strategy=QueryStrategy.SINGLE_SOURCE,
        secondary=[IntentType.COMPARISON],
        entities=[_entity("brand", "LG"), _entity("brand", "Panasonic")],
    )
    assert decide_strategy(state).strategy == QueryStrategy.MULTI_SOURCE


def test_sub_query_hard_limit_is_four():
    models = [f"M{i}" for i in range(6)]
    state = _state(
        IntentType.COMPARISON,
        strategy=QueryStrategy.MULTI_SOURCE,
        entities=[_entity("product_model", model) for model in models],
    )
    assert len(decompose_query(state)) == 4
    assert len(decompose_query(state, max_sub_queries=6)) == 4


def test_multiple_confirmed_error_codes_route_and_decompose_separately():
    from app.services.orchestration.decision_engine import decide_strategy

    state = _state(
        IntentType.ERROR_CODE_LOOKUP,
        strategy=QueryStrategy.SINGLE_SOURCE,
        entities=[
            _entity("brand", "LG"),
            _entity("error_code", "IE"),
            _entity("error_code", "OE"),
        ],
    )
    decision = decide_strategy(state)
    assert decision.strategy == QueryStrategy.MULTI_SOURCE
    assert decision.has_multiple_sub_queries
    state.strategy = decision.strategy
    tasks = decompose_query(state)
    assert [t.error_code for t in tasks] == ["IE", "OE"]
    assert [[e.canonical_value for e in t.entities] for t in tasks] == [
        ["LG", "IE"],
        ["LG", "OE"],
    ]


def test_multiple_error_tasks_remove_other_error_codes_from_query():
    state = _state(
        IntentType.ERROR_CODE_LOOKUP,
        strategy=QueryStrategy.MULTI_SOURCE,
        entities=[
            _entity("brand", "LG"),
            _entity("error_code", "IE"),
            _entity("error_code", "OE"),
        ],
    )
    state.normalized_query = "Máy giặt LG F2515SNTG báo lỗi IE hoặc OE xử lý sao?"

    first, second = decompose_query(state)

    assert "IE" in first.query
    assert "OE" not in first.query
    assert "OE" in second.query
    assert "IE" not in second.query


def test_multiple_errors_keep_model_comparison_precedence():
    state = _state(
        IntentType.COMPARISON,
        strategy=QueryStrategy.MULTI_SOURCE,
        entities=[
            _entity("product_model", "M1"),
            _entity("product_model", "M2"),
            _entity("error_code", "IE"),
            _entity("error_code", "OE"),
        ],
    )
    assert [t.product_model for t in decompose_query(state)] == ["M1", "M2"]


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
