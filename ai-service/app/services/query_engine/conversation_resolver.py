"""Layer 2C: safe multi-turn context inheritance with ambiguity detection."""

import re

from app.services.orchestration.state import IntentType, QueryState
from app.services.query_engine.entity_extractor import extract_entities
from app.services.query_engine.query_normalizer import normalize_query_text
from pydantic import BaseModel, Field

_REFERENCE_MARKERS_RE = re.compile(
    r"\b(?:nó|máy\s+này|sản\s+phẩm\s+này|model\s+này|thiết\s+bị\s+này|"
    r"cái\s+này|cái\s+kia|mẫu\s+kia|chiếc\s+kia|thế\s+còn|vậy\s+còn|"
    r"còn\s+bảo\s+hành|xử\s+lý\s+thế\s+nào|làm\s+sao)\b",
    re.IGNORECASE | re.UNICODE,
)
_PRODUCT_INTENTS: frozenset[IntentType] = frozenset(
    {
        IntentType.ERROR_CODE_LOOKUP,
        IntentType.TROUBLESHOOTING,
        IntentType.MANUAL_USAGE,
        IntentType.SPECIFICATION,
        IntentType.WARRANTY,
        IntentType.COMPARISON,
    }
)


class ConversationResolutionUpdate(BaseModel):
    extracted_brands: list[str] = Field(default_factory=list)
    extracted_models: list[str] = Field(default_factory=list)
    resolved_from_history: bool = False
    history_ambiguity_flag: bool = False
    requires_clarification: bool = False
    clarification_reason: str | None = None
    clarification_candidates: list[str] = Field(default_factory=list)


def resolve_conversation_context(  # noqa: C901
    state: QueryState,
    *,
    history_window: int = 6,
) -> ConversationResolutionUpdate:  # noqa: C901
    """Inherit brand/model from recent history only when unambiguous and on-topic."""
    brands = list(state.extracted_brands)
    models = list(state.extracted_models)

    if brands or models:
        return ConversationResolutionUpdate(
            extracted_brands=brands,
            extracted_models=models,
        )

    if not state.history:
        return ConversationResolutionUpdate()

    has_ref_marker = bool(_REFERENCE_MARKERS_RE.search(state.normalized_query))
    needs_product_context = state.intent in _PRODUCT_INTENTS
    if not has_ref_marker and not needs_product_context:
        return ConversationResolutionUpdate()

    recent_turns = state.history[-history_window:]
    history_models: list[str] = []
    history_brands: list[str] = []

    for turn in reversed(recent_turns):
        content = turn.get("content") if isinstance(turn, dict) else None
        if not isinstance(content, str) or not content.strip():
            continue
        norm = normalize_query_text(content)
        extracted = extract_entities(content, norm)
        for model in extracted.models:
            if model not in history_models:
                history_models.append(model)
        for brand in extracted.brands:
            if brand not in history_brands:
                history_brands.append(brand)

    if len(history_models) >= 2:
        return ConversationResolutionUpdate(
            extracted_brands=history_brands[:1],
            extracted_models=[],
            resolved_from_history=False,
            history_ambiguity_flag=True,
            requires_clarification=True,
            clarification_reason="ambiguous_history_models",
            clarification_candidates=history_models[:4],
        )

    if history_models or history_brands:
        return ConversationResolutionUpdate(
            extracted_brands=history_brands[:1],
            extracted_models=history_models[:1],
            resolved_from_history=True,
        )

    return ConversationResolutionUpdate()
