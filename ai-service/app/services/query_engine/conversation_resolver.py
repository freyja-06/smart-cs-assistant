"""Layer 2C: safe multi-turn context inheritance with ambiguity detection."""

import re

from app.services.document_catalog import CatalogMemoryIndex
from app.services.orchestration.state import IntentType, QueryState
from app.services.query_engine.entity_extractor import extract_entities
from app.services.query_engine.intent_classifier import classify_intent
from app.services.query_engine.query_normalizer import (
    compile_folded_regex,
    detect_query_category,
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
    }
)
_SLOT_FILL_SWITCH_GUARD_RE = re.compile(
    r"\b(?:chuyen\s+sang|doi\s+sang|dang\s+dung|moi\s+mua)\b",
    re.IGNORECASE,
)
_KNOWN_BRAND_SLOT_TOKENS: frozenset[str] = frozenset(
    {
        "asus",
        "daikin",
        "lg",
        "link",
        "pana",
        "panasonic",
        "philip",
        "philips",
        "phillips",
        "samsung",
        "sony",
        "toshiba",
        "tp",
        "tplink",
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


_SLOT_FILL_EXTRA_FILLERS: frozenset[str] = _CATEGORY_FOLLOWUP_FILLERS | {
    "ad",
    "ban",
    "dong",
    "hang",
    "hieu",
    "ma",
    "mau",
    "model",
    "oi",
    "shop",
}


def _is_entity_only_slot_fill(
    normalized_query: str,
    brands: list[str],
    models: list[str],
    intent: IntentType,
    error_codes: list[str],
    catalog_index: CatalogMemoryIndex | None = None,
) -> bool:
    """True when turn 2 only supplies brand/model to fill a missing slot."""
    if intent not in {IntentType.UNKNOWN, IntentType.MANUAL_USAGE} or error_codes:
        return False
    if len(normalized_query.split()) > 8:
        return False
    folded = fold_query_text(normalized_query).casefold()
    if _SLOT_FILL_SWITCH_GUARD_RE.search(folded):
        return False

    entity_tokens: set[str] = set(_KNOWN_BRAND_SLOT_TOKENS)
    if catalog_index is not None:
        for item in (*catalog_index.brands_set, *catalog_index.models_set):
            item_folded = fold_query_text(item).casefold()
            entity_tokens.update(re.findall(r"[a-z0-9]+", item_folded))
    for item in [*brands, *models]:
        item_folded = fold_query_text(item).casefold()
        entity_tokens.update(re.findall(r"[a-z0-9]+", item_folded))
    # Sub-code model tokens (e.g. CS-U12BKH-8 before canonical CU/CS- expansion)
    for token in re.findall(r"[a-z0-9]+", folded):
        if any(ch.isdigit() for ch in token) and any(ch.isalpha() for ch in token):
            entity_tokens.add(token)

    remainder = _CATEGORY_FOLLOWUP_RE_FOLDED.sub(" ", folded)
    leftover = [
        tok
        for tok in re.findall(r"[a-z0-9]+", remainder)
        if tok not in _SLOT_FILL_EXTRA_FILLERS
        and tok not in entity_tokens
        and not tok.isdigit()
    ]
    return not leftover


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


def _inherit_slot_filling_from_last_user_turn(
    state: QueryState,
    brands: list[str],
    models: list[str],
    recent_turns: list[dict],
    catalog_index: CatalogMemoryIndex | None,
) -> ConversationResolutionUpdate:
    for turn in reversed(recent_turns):
        if not _is_user_turn(turn):
            continue
        content = turn.get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        norm = normalize_query_text(content)
        extracted = extract_entities(content, norm, catalog_index=catalog_index)
        classified = classify_intent(norm, extracted)
        prev_intent = (
            classified.intent if classified.intent in _PRODUCT_INTENTS else None
        )
        inherited_codes = list(state.extracted_error_codes) or list(
            extracted.error_codes
        )
        if prev_intent is None and inherited_codes:
            prev_intent = IntentType.ERROR_CODE_LOOKUP
        if prev_intent is not None or inherited_codes:
            return ConversationResolutionUpdate(
                extracted_brands=brands,
                extracted_models=models,
                extracted_error_codes=inherited_codes,
                intent=prev_intent,
                resolved_from_history=True,
            )
        break
    return ConversationResolutionUpdate(
        extracted_brands=brands,
        extracted_models=models,
    )


def _model_categories_from_catalog(
    model: str, catalog_index: CatalogMemoryIndex
) -> set[str]:
    cats: set[str] = set()
    key = model.casefold()
    candidates = [key, *catalog_index.model_subcodes_map.get(key, ())]
    for cand in candidates:
        for entry in catalog_index.entries_by_model.get(cand.casefold(), ()):
            if entry.category:
                cats.add(entry.category)
    return cats


def _infer_history_categories(
    entity_turn_texts: list[str],
    history_models: list[str],
    history_brands: list[str],
    catalog_index: CatalogMemoryIndex | None,
) -> set[str]:
    """Infer device categories associated with the inherited brand/model context."""
    categories: set[str] = set()
    if entity_turn_texts:
        explicit_cat = detect_query_category(entity_turn_texts[0])
        if explicit_cat:
            categories.add(explicit_cat)

    if catalog_index is not None:
        for model in history_models:
            categories.update(_model_categories_from_catalog(model, catalog_index))
        if not categories:
            for brand in history_brands:
                for entry in catalog_index.entries_by_brand.get(brand.casefold(), ()):
                    if entry.doc_type != "warranty_policy" and entry.category:
                        categories.add(entry.category)
    return categories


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
        if state.history and _is_entity_only_slot_fill(
            state.normalized_query,
            brands,
            models,
            state.intent,
            state.extracted_error_codes,
            catalog_index=catalog_index,
        ):
            return _inherit_slot_filling_from_last_user_turn(
                state,
                brands,
                models,
                state.history[-history_window:],
                catalog_index,
            )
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
    query_category = detect_query_category(state.normalized_query)
    has_category_followup = bool(
        query_category
        or _CATEGORY_FOLLOWUP_RE.search(state.normalized_query)
        or _CATEGORY_FOLLOWUP_RE_FOLDED.search(folded_query)
    )
    needs_product_context = (
        state.intent in _PRODUCT_INTENTS
        or state.intent is IntentType.UNKNOWN
        or state.intent is IntentType.ACTION_REQUEST
    )
    if not has_ref_marker and not has_category_followup and not needs_product_context:
        return ConversationResolutionUpdate()

    recent_turns = state.history[-history_window:]
    history_models: list[str] = []
    history_brands: list[str] = []
    history_error_codes: list[str] = []
    entity_turn_texts: list[str] = []

    for turn in reversed(recent_turns):
        if not _is_user_turn(turn):
            continue
        content = turn.get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        norm = normalize_query_text(content)
        extracted = extract_entities(content, norm, catalog_index=catalog_index)
        if extracted.models or extracted.brands:
            entity_turn_texts.append(norm)
        for model in extracted.models:
            if model not in history_models:
                history_models.append(model)
        for brand in extracted.brands:
            if brand not in history_brands:
                history_brands.append(brand)
        for code in extracted.error_codes:
            if code.casefold() not in {item.casefold() for item in history_error_codes}:
                history_error_codes.append(code)

    if (history_models or history_brands) and query_category is not None:
        history_categories = _infer_history_categories(
            entity_turn_texts,
            history_models,
            history_brands,
            catalog_index,
        )
        if history_categories and query_category not in history_categories:
            return ConversationResolutionUpdate()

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
