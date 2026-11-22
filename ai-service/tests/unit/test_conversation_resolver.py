from app.services.orchestration.state import IntentType, QueryState
from app.services.query_engine.conversation_resolver import (
    resolve_conversation_context,
)
from app.services.query_engine.entity_extractor import extract_entities
from app.services.query_engine.query_normalizer import normalize_query_text


def _build_state(query: str, history: list[dict], intent: IntentType) -> QueryState:
    norm = normalize_query_text(query)
    ent = extract_entities(query, norm)
    return QueryState(
        trace_id="t-conv",
        raw_query=query,
        normalized_query=norm,
        history=history,
        intent=intent,
        extracted_brands=ent.brands,
        extracted_models=ent.models,
        extracted_error_codes=ent.error_codes,
    )


def test_inherits_single_model_on_followup_reference():
    history = [
        {"role": "user", "content": "Máy giặt LG T2310VBTN báo lỗi IE là gì?"},
        {"role": "assistant", "content": "Lỗi IE là lỗi cấp nước."},
    ]
    state = _build_state(
        "Thế còn bảo hành của nó thì sao?", history, IntentType.WARRANTY
    )
    upd = resolve_conversation_context(state)
    assert upd.resolved_from_history is True
    assert upd.extracted_models == ["T2310VBTN"]
    assert upd.history_ambiguity_flag is False


def test_does_not_inherit_old_model_when_user_switches_brand():
    history = [
        {"role": "user", "content": "Máy giặt LG T2310VBTN báo lỗi IE là gì?"},
    ]
    state = _build_state(
        "Còn điều hòa Panasonic thì bảo hành bao lâu?", history, IntentType.WARRANTY
    )
    upd = resolve_conversation_context(state)
    assert upd.resolved_from_history is False
    assert upd.extracted_models == []
    assert upd.extracted_brands == ["Panasonic"]


def test_flags_ambiguity_when_two_models_in_recent_history():
    history = [
        {
            "role": "user",
            "content": "So sánh Philips HD9252/90 và HD9270/90",
        },
        {
            "role": "assistant",
            "content": "HD9252/90 có dung tích nhỏ hơn HD9270/90.",
        },
    ]
    state = _build_state("Còn cái kia bảo hành thế nào?", history, IntentType.WARRANTY)
    upd = resolve_conversation_context(state)
    assert upd.history_ambiguity_flag is True
    assert upd.requires_clarification is True
    assert set(upd.clarification_candidates) == {"HD9252/90", "HD9270/90"}
