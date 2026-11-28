"""Layer 2C: safe multi-turn context inheritance with ambiguity detection."""

import re

from app.services.document_catalog import CatalogMemoryIndex
from app.services.orchestration.state import IntentType, QueryState
from app.services.query_engine.entity_extractor import extract_entities
from app.services.query_engine.query_normalizer import (
    compile_folded_regex,
    fold_query_text,
    normalize_query_text,
)
from pydantic import BaseModel, Field

_REFERENCE_MARKERS_RE = re.compile(
    r"\b(?:nó|máy\s+này|sản\s+phẩm\s+này|model\s+này|thiết\s+bị\s+này|"
    r"cái\s+này|cái\s+kia|mẫu\s+kia|chiếc\s+kia|thế\s+còn|vậy\s+còn|"
    r"còn\s+bảo\s+hành|xử\s+lý\s+thế\s+nào|làm\s+sao)\b",
    re.IGNORECASE | re.UNICODE,
)
_EXPLICIT_UNCERTAINTY_RE = re.compile(
    r"\b(?:chưa\s+rõ\s+(?:lỗi|mã\s+máy|model|hãng|vấn\s+đề)|"
    r"chưa\s+xác\s+định\s+(?:hãng|model|mã\s+máy)|"
    r"không\s+chắc\s+(?:máy\s+nào|model\s+nào|mã\s+nào)|"
    r"không\s+nhớ\s+(?:mã|lịch|chính\s+xác)|chưa\s+biết\s+ngày\s+nào|"
    r"cung\s+cấp\s+sau|như\s+tin\s+nhắn\s+trước|"
    r"bảo\s+hành\s+hay\s+kỹ\s+thuật\s+đều\s+được|"
    r"không\s+nhớ\s+chính\s+xác|đọc\s+không\s+rõ|"
    r"không\s+rõ\s+(?:model|mã\s+máy))\b",
    re.IGNORECASE | re.UNICODE,
)
_ORPHAN_REFERENCE_RE = re.compile(
    r"\b(?:cái\s+máy\s+hôm\s+trước|chiếc\s+máy\s+còn\s+lại|"
    r"chiếc\s+máy\s+đang\s+dùng|model\s+này|dòng\s+máy\s+đó|"
    r"sản\s+phẩm\s+này|thiết\s+bị\s+này|thiết\s+bị\s+nào\s+vậy|"
    r"lỗi\s+đó|lỗi\s+này|lỗi\s+vừa\s+rồi|mã\s+đó|như\s+lần\s+trước|"
    r"nó\s+lại|nó\s+vẫn|cách\s+cũ|tình\s+trạng\s+(?:cũ|này)|hôm\s+qua|"
    r"hướng\s+dẫn\s+trước|lỗi\s+này\s+có\s+nghiêm\s+trọng)\b",
    re.IGNORECASE | re.UNICODE,
)
_CATEGORY_FOLLOWUP_RE = re.compile(
    r"\b(?:máy\s+giặt|điều\s+hòa|điều\s+hoà|máy\s+lạnh|dàn\s+lạnh|"
    r"nồi\s+chiên|air\s*fryer|thiết\s+bị\s+mạng|router|máy\s+giă\w*)\b",
    re.IGNORECASE | re.UNICODE,
)

_REFERENCE_MARKERS_RE_FOLDED = compile_folded_regex(_REFERENCE_MARKERS_RE)
_EXPLICIT_UNCERTAINTY_RE_FOLDED = compile_folded_regex(_EXPLICIT_UNCERTAINTY_RE)
_ORPHAN_REFERENCE_RE_FOLDED = compile_folded_regex(_ORPHAN_REFERENCE_RE)
_CATEGORY_FOLLOWUP_RE_FOLDED = compile_folded_regex(_CATEGORY_FOLLOWUP_RE)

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
_NON_INHERITING_INTENTS: frozenset[IntentType] = frozenset(
    {
        IntentType.GREETING,
        IntentType.OUT_OF_DOMAIN,
        IntentType.ACTION_REQUEST,
    }
)


_CATEGORY_FOLLOWUP_FILLERS: frozenset[str] = frozenset(
    {
        "a",
        "bi",
        "cai",
        "chiec",
        "con",
        "cua",
        "da",
        "dung",
        "giup",
        "la",
        "loai",
        "may",
        "minh",
        "nha",
        "nhe",
        "roi",
        "thi",
        "toi",
        "vang",
        "vay",
    }
)


def _is_user_turn(turn: object) -> bool:
    """Treat role-less turns as user turns for backward-compatible test fixtures."""
    if not isinstance(turn, dict):
        return False
    role = turn.get("role")
    if role is None:
        return True
    return str(role).strip().casefold() == "user"


def _is_category_only_followup(query: str) -> bool:
    """True when a query is just a device category plus filler particles."""
    folded = fold_query_text(query).casefold()
    if not _CATEGORY_FOLLOWUP_RE_FOLDED.search(folded):
        return False
    remainder = _CATEGORY_FOLLOWUP_RE_FOLDED.sub(" ", folded)
    tokens = [
        token
        for token in re.findall(r"[a-z0-9]+", remainder)
        if token not in _CATEGORY_FOLLOWUP_FILLERS
    ]
    return not tokens


class ConversationResolutionUpdate(BaseModel):
    extracted_brands: list[str] = Field(default_factory=list)
    extracted_models: list[str] = Field(default_factory=list)
    extracted_error_codes: list[str] = Field(default_factory=list)
    intent: IntentType | None = None
    resolved_from_history: bool = False
    history_ambiguity_flag: bool = False
    requires_clarification: bool = False
    clarification_reason: str | None = None
    clarification_candidates: list[str] = Field(default_factory=list)


def resolve_conversation_context(  # noqa: C901
    state: QueryState,
    *,
    history_window: int = 6,
    catalog_index: CatalogMemoryIndex | None = None,
) -> ConversationResolutionUpdate:  # noqa: C901
    """Inherit brand/model from recent history only when unambiguous and on-topic."""
    brands = list(state.extracted_brands)
    models = list(state.extracted_models)
    folded_query = fold_query_text(state.normalized_query)

    if not state.history and (
        _EXPLICIT_UNCERTAINTY_RE.search(state.normalized_query)
        or _EXPLICIT_UNCERTAINTY_RE_FOLDED.search(folded_query)
    ):
        return ConversationResolutionUpdate(
            extracted_brands=brands,
            extracted_models=models,
            requires_clarification=True,
            clarification_reason="user_expressed_uncertainty",
        )

    if brands or models:
        return ConversationResolutionUpdate(
            extracted_brands=brands,
            extracted_models=models,
        )

    if state.intent in _NON_INHERITING_INTENTS:
        return ConversationResolutionUpdate()

    if not state.history:
        if state.intent in {
            IntentType.TROUBLESHOOTING,
            IntentType.ERROR_CODE_LOOKUP,
        } and (
            state.intent == IntentType.TROUBLESHOOTING
            or _ORPHAN_REFERENCE_RE.search(state.normalized_query)
            or _ORPHAN_REFERENCE_RE_FOLDED.search(folded_query)
        ):
            return ConversationResolutionUpdate(
                requires_clarification=True,
                clarification_reason="missing_product_scope_no_history",
            )
        if (
            state.intent != IntentType.ACTION_REQUEST
            and not state.extracted_error_codes
            and (
                _ORPHAN_REFERENCE_RE.search(state.normalized_query)
                or _ORPHAN_REFERENCE_RE_FOLDED.search(folded_query)
            )
        ):
            return ConversationResolutionUpdate(
                requires_clarification=True,
                clarification_reason="orphan_reference_without_history",
            )
        return ConversationResolutionUpdate()

    has_ref_marker = bool(
        _REFERENCE_MARKERS_RE.search(state.normalized_query)
        or _REFERENCE_MARKERS_RE_FOLDED.search(folded_query)
        or _ORPHAN_REFERENCE_RE.search(state.normalized_query)
        or _ORPHAN_REFERENCE_RE_FOLDED.search(folded_query)
    )
    has_category_followup = bool(
        _CATEGORY_FOLLOWUP_RE.search(state.normalized_query)
        or _CATEGORY_FOLLOWUP_RE_FOLDED.search(folded_query)
    )
    needs_product_context = (
        state.intent in _PRODUCT_INTENTS or state.intent is IntentType.UNKNOWN
    )
    if not has_ref_marker and not has_category_followup and not needs_product_context:
        return ConversationResolutionUpdate()

    recent_turns = state.history[-history_window:]
    history_models: list[str] = []
    history_brands: list[str] = []
    history_error_codes: list[str] = []

    for turn in reversed(recent_turns):
        if not _is_user_turn(turn):
            continue
        content = turn.get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        norm = normalize_query_text(content)
        extracted = extract_entities(content, norm, catalog_index=catalog_index)
        for model in extracted.models:
            if model not in history_models:
                history_models.append(model)
        for brand in extracted.brands:
            if brand not in history_brands:
                history_brands.append(brand)
        for code in extracted.error_codes:
            if code.casefold() not in {item.casefold() for item in history_error_codes}:
                history_error_codes.append(code)

    if len(history_models) >= 2 or len(history_brands) >= 2:
        return ConversationResolutionUpdate(
            extracted_brands=history_brands[:1],
            extracted_models=[],
            extracted_error_codes=(
                list(state.extracted_error_codes) or history_error_codes
            ),
            resolved_from_history=False,
            history_ambiguity_flag=True,
            requires_clarification=True,
            clarification_reason="ambiguous_history_models",
            clarification_candidates=history_models[:4],
        )

    if history_models or history_brands:
        inherited_codes = list(state.extracted_error_codes) or history_error_codes
        inherited_intent = state.intent
        if state.intent is IntentType.UNKNOWN:
            inherited_intent = (
                IntentType.ERROR_CODE_LOOKUP
                if inherited_codes
                else IntentType.MANUAL_USAGE
            )
        return ConversationResolutionUpdate(
            extracted_brands=history_brands[:1],
            extracted_models=history_models[:1],
            extracted_error_codes=inherited_codes,
            intent=inherited_intent,
            resolved_from_history=True,
        )

    is_category_only_followup = _is_category_only_followup(state.normalized_query)
    if (
        history_error_codes
        and not state.extracted_error_codes
        and (
            has_category_followup
            or has_ref_marker
            or state.intent is IntentType.UNKNOWN
        )
    ):
        inherited_intent = state.intent
        if state.intent is IntentType.UNKNOWN or is_category_only_followup:
            inherited_intent = IntentType.ERROR_CODE_LOOKUP
        return ConversationResolutionUpdate(
            extracted_error_codes=history_error_codes,
            intent=inherited_intent,
            resolved_from_history=True,
        )

    return ConversationResolutionUpdate()
