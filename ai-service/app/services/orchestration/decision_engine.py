"""Deterministic 9-tier Decision Engine routing QueryState without LLM planning."""

import re

from app.config import PipelineTuningSettings
from app.services.entity_resolution.alias_matcher import is_all_brands_query
from app.services.orchestration.state import IntentType, QueryState, QueryStrategy
from app.services.query_engine.ood_patterns import is_hard_ood
from app.services.query_engine.query_normalizer import (
    compile_folded_regex,
    fold_query_text,
)
from pydantic import BaseModel

_MANUAL_DOC_INTENTS = {
    IntentType.ERROR_CODE_LOOKUP,
    IntentType.TROUBLESHOOTING,
    IntentType.MANUAL_USAGE,
    IntentType.SPECIFICATION,
}

_COMMERCIAL_OOD_RE = re.compile(
    r"\b(?:giá\s+bán|giá\s+bao\s+nhiêu|bao\s+nhiêu\s+tiền|"
    r"khuyến\s+mãi|giảm\s+giá|mua\s+ở\s+đâu|"
    r"địa\s+chỉ\s+trung\s+tâm|trung\s+tâm\s+bảo\s+hành\s+gần)\b",
    re.IGNORECASE | re.UNICODE,
)
_COMMERCIAL_OOD_RE_FOLDED = compile_folded_regex(_COMMERCIAL_OOD_RE)
_WARRANTY_RETURN_GUARD_RE = re.compile(
    r"\b(?:đổi\s+trả|bảo\s+hành|hoàn\s+tiền)\b",
    re.IGNORECASE | re.UNICODE,
)
_WARRANTY_RETURN_GUARD_RE_FOLDED = compile_folded_regex(_WARRANTY_RETURN_GUARD_RE)


def _is_commercial_ood(normalized_query: str) -> bool:
    folded = fold_query_text(normalized_query)
    if _WARRANTY_RETURN_GUARD_RE.search(
        normalized_query
    ) or _WARRANTY_RETURN_GUARD_RE_FOLDED.search(folded):
        return False
    return bool(
        _COMMERCIAL_OOD_RE.search(normalized_query)
        or _COMMERCIAL_OOD_RE_FOLDED.search(folded)
    )


class DecisionResult(BaseModel):
    strategy: QueryStrategy
    requires_retrieval: bool
    has_multiple_sub_queries: bool
    reason: str


def _confirmed_entities(state: QueryState, entity_type: str) -> list[str]:
    values: list[str] = []
    seen: set[str] = set()
    for entity in state.resolved_entities:
        if (
            entity.entity_type == entity_type
            and entity.is_confirmed
            and entity.canonical_value
        ):
            key = entity.canonical_value.casefold()
            if key not in seen:
                seen.add(key)
                values.append(entity.canonical_value)
    return values


_CONCRETE_ISSUE_RE = re.compile(
    r"\b(?:không\s+xả|không\s+chạy|không\s+lạnh|không\s+làm\s+lạnh|"
    r"không\s+nóng|"
    r"không\s+làm\s+mát|làm\s+lạnh\s+yếu|nóng\s+bất\s+thường|"
    r"không\s+hiển\s+thị|"
    r"phát\s+ra\s+khói|bốc\s+khói|không\s+cấp\s+nước|"
    r"chạy\s+liên\s+tục\s+không\s+ngắt|rò\s+điện|bị\s+chập|"
    r"không\s+khởi\s+động|không\s+vắt|không\s+nhận|không\s+lên\s+nguồn|"
    r"mất\s+nguồn|chảy\s+nước|rò\s+nước|rung|tiếng\s+(?:ồn|kêu)|"
    r"tự\s+tắt|tự\s+ngắt|dừng\s+giữa\s+chu\s+trình|tái\s+diễn|"
    r"báo\s+(?=[a-z0-9]*\d)[a-z0-9]+|lỗi\s+(?=[a-z0-9]*\d)[a-z0-9]+|"
    r"hư|hỏng)\b",
    re.IGNORECASE | re.UNICODE,
)
_GENERIC_ISSUE_RE = re.compile(
    r"\b(?:bị\s+lỗi|có\s+vấn\s+đề|gặp\s+sự\s+cố)\b",
    re.IGNORECASE | re.UNICODE,
)
_CONCRETE_ISSUE_RE_FOLDED = compile_folded_regex(_CONCRETE_ISSUE_RE)
_GENERIC_ISSUE_RE_FOLDED = compile_folded_regex(_GENERIC_ISSUE_RE)


def _has_concrete_issue_description(normalized_query: str) -> bool:
    folded_query = fold_query_text(normalized_query)
    if not (
        _CONCRETE_ISSUE_RE.search(normalized_query)
        or _CONCRETE_ISSUE_RE_FOLDED.search(folded_query)
    ):
        return False
    return not (
        _GENERIC_ISSUE_RE.fullmatch(normalized_query.strip())
        or _GENERIC_ISSUE_RE_FOLDED.fullmatch(folded_query.strip())
    )


def _has_cross_doc_type_intents(state: QueryState) -> bool:
    intents = {state.intent, *state.secondary_intents}
    return IntentType.WARRANTY in intents and bool(intents & _MANUAL_DOC_INTENTS)


def _is_multi_product_comparison(state: QueryState) -> bool:
    models = _confirmed_entities(state, "product_model")
    brands = _confirmed_entities(state, "brand")
    if (
        state.intent == IntentType.COMPARISON
        or IntentType.COMPARISON in state.secondary_intents
    ):
        return len(models) >= 2 or len(brands) >= 2
    return len(models) >= 2 and state.intent != IntentType.WARRANTY


def decide_strategy(  # noqa: C901
    state: QueryState,
    tuning: PipelineTuningSettings | None = None,
) -> DecisionResult:
    """Evaluate strict precedence tiers to pick a QueryStrategy deterministically."""
    _ = tuning
    if state.input_status != "valid":
        return DecisionResult(
            strategy=QueryStrategy.REJECT_INVALID_INPUT,
            requires_retrieval=False,
            has_multiple_sub_queries=False,
            reason=f"input_status={state.input_status}",
        )
    if state.is_prompt_injection or state.is_unsafe_request:
        return DecisionResult(
            strategy=QueryStrategy.SAFE_RESPONSE,
            requires_retrieval=False,
            has_multiple_sub_queries=False,
            reason="prompt_injection_detected",
        )

    brands = _confirmed_entities(state, "brand")
    models = _confirmed_entities(state, "product_model")
    errors = _confirmed_entities(state, "error_code")
    has_entity = bool(
        brands
        or models
        or errors
        or state.extracted_brands
        or state.extracted_models
        or state.extracted_error_codes
    )

    if state.intent == IntentType.GREETING and not has_entity:
        return DecisionResult(
            strategy=QueryStrategy.DIRECT_RESPONSE,
            requires_retrieval=False,
            has_multiple_sub_queries=False,
            reason="general_chat_greeting",
        )
    if state.intent == IntentType.OUT_OF_DOMAIN and (
        (not brands and not models and not errors)
        or _is_commercial_ood(state.normalized_query)
        or is_hard_ood(state.normalized_query)
        or is_hard_ood(fold_query_text(state.normalized_query))
    ):
        return DecisionResult(
            strategy=QueryStrategy.OUT_OF_DOMAIN_RESPONSE,
            requires_retrieval=False,
            has_multiple_sub_queries=False,
            reason="out_of_domain_query",
        )
    if state.intent == IntentType.ACTION_REQUEST:
        if state.requires_clarification or state.history_ambiguity_flag:
            return DecisionResult(
                strategy=QueryStrategy.CLARIFICATION,
                requires_retrieval=False,
                has_multiple_sub_queries=False,
                reason=state.clarification_reason or "action_requires_clarification",
            )
        has_issue = _has_concrete_issue_description(state.normalized_query)
        if not (
            ((models or brands or errors) and (has_issue or errors))
            or (
                has_issue
                and (len(state.normalized_query.split()) >= 10 or state.history)
            )
        ):
            return DecisionResult(
                strategy=QueryStrategy.CLARIFICATION,
                requires_retrieval=False,
                has_multiple_sub_queries=False,
                reason="action_request_missing_details",
            )
        return DecisionResult(
            strategy=QueryStrategy.ACTION_WORKFLOW,
            requires_retrieval=False,
            has_multiple_sub_queries=False,
            reason="action_request_confirmed",
        )
    if (
        state.extracted_brands
        and not brands
        and not models
        and not (
            state.clarification_reason in {"ambiguous_model", "ambiguous_brand"}
            and state.clarification_candidates
        )
    ):
        return DecisionResult(
            strategy=QueryStrategy.FALLBACK,
            requires_retrieval=False,
            has_multiple_sub_queries=False,
            reason="unindexed_brand_fail_closed",
        )
    if state.requires_clarification or state.history_ambiguity_flag:
        return DecisionResult(
            strategy=QueryStrategy.CLARIFICATION,
            requires_retrieval=False,
            has_multiple_sub_queries=False,
            reason=state.clarification_reason or "entity_or_history_ambiguity",
        )
    if (
        state.intent == IntentType.WARRANTY
        and not brands
        and not models
        and not is_all_brands_query(state.normalized_query)
    ):
        return DecisionResult(
            strategy=QueryStrategy.CLARIFICATION,
            requires_retrieval=False,
            has_multiple_sub_queries=False,
            reason="unscoped_warranty_query",
        )
    if (
        _has_cross_doc_type_intents(state)
        or _is_multi_product_comparison(state)
        or len({error.casefold() for error in errors}) >= 2
    ):
        return DecisionResult(
            strategy=QueryStrategy.MULTI_SOURCE,
            requires_retrieval=True,
            has_multiple_sub_queries=True,
            reason="multi_source_required",
        )
    if state.intent != IntentType.UNKNOWN or has_entity:
        return DecisionResult(
            strategy=QueryStrategy.SINGLE_SOURCE,
            requires_retrieval=True,
            has_multiple_sub_queries=False,
            reason="single_source_retrieval",
        )
    return DecisionResult(
        strategy=QueryStrategy.FALLBACK,
        requires_retrieval=False,
        has_multiple_sub_queries=False,
        reason="fallback_default",
    )
