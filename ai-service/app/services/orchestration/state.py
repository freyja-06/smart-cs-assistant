"""Unified Pydantic v2 state contract shared across the deterministic pipeline."""

from enum import Enum
from typing import Annotated, Any, Callable, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


def _immutable_guard(
    field_name: str, *, initial_default: Any = None
) -> Callable[[T, T], T]:
    """LangGraph reducer blocking downstream mutation of immutable scope fields."""

    def _reducer(current: T, update: T) -> T:
        if update is None:
            return current
        if current is None:
            return update
        if current == "" and update != "":
            return update
        if current == initial_default and update != initial_default:
            return update
        if update != current:
            raise ValueError(
                f"Immutable QueryState field '{field_name}' mutation blocked: "
                f"{current!r} -> {update!r}"
            )
        return current

    return _reducer


class QueryStrategy(str, Enum):
    DIRECT_RESPONSE = "direct_response"
    SINGLE_SOURCE = "single_source"
    MULTI_SOURCE = "multi_source"
    CLARIFICATION = "clarification"
    FALLBACK = "fallback"
    ACTION_WORKFLOW = "action_workflow"
    SAFE_RESPONSE = "safe_response"
    OUT_OF_DOMAIN_RESPONSE = "out_of_domain_response"
    REJECT_INVALID_INPUT = "reject_invalid_input"


class IntentType(str, Enum):
    GREETING = "GENERAL_CHAT"
    ERROR_CODE_LOOKUP = "ERROR_CODE"
    TROUBLESHOOTING = "TROUBLESHOOTING"
    MANUAL_USAGE = "MANUAL_USAGE"
    SPECIFICATION = "SPECIFICATION"
    WARRANTY = "WARRANTY"
    COMPARISON = "COMPARISON"
    ACTION_REQUEST = "ACTION_REQUEST"
    OUT_OF_DOMAIN = "OUT_OF_DOMAIN"
    UNKNOWN = "UNKNOWN"


class EvidenceStatus(str, Enum):
    SUFFICIENT = "sufficient"
    PARTIAL = "partial"
    NOT_FOUND = "not_found"
    CONFLICTED = "conflicted"


class EntityResolutionItem(BaseModel):
    entity_type: Literal["brand", "product_model", "error_code", "category", "doc_type"]
    original_value: str
    canonical_value: str | None = None
    match_type: Literal["exact", "normalized_exact", "alias", "fuzzy", "none"]
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    is_confirmed: bool = False
    candidates: list[str] = Field(default_factory=list)


class ConfidenceBreakdown(BaseModel):
    intent_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    brand_resolution_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    model_resolution_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    error_code_resolution_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    source_selection_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    evidence_sufficiency: float = Field(default=0.0, ge=0.0, le=1.0)


class QuerySubTask(BaseModel):
    sub_query_id: str
    query: str
    intent: IntentType
    document_types: list[str] = Field(default_factory=list)
    brand: str | None = None
    product_model: str | None = None
    error_code: str | None = None
    selected_document_ids: list[str] = Field(default_factory=list)
    include_general_docs: bool = False
    entities: list[EntityResolutionItem] = Field(default_factory=list)


class RetrievalRequest(BaseModel):
    sub_query_id: str = "Q1"
    query: str
    document_ids: list[str] = Field(default_factory=list)
    brand: str | None = None
    product_model: str | None = None
    error_code: str | None = None
    document_types: list[str] = Field(default_factory=list)
    include_general_docs: bool = False
    top_k: int = Field(default=8, ge=1, le=20)
    vector_weight: float = 1.0
    fts_weight: float = 0.8


class EvidenceItem(BaseModel):
    evidence_id: str
    sub_query_id: str
    document_id: str
    chunk_id: str
    chunk_index: int = 0
    content: str
    file_name: str
    brand: str | None = None
    product_model: str | None = None
    document_type: str | None = None
    section_title: str | None = None
    page_number: int | None = None
    vector_score: float | None = None
    lexical_score: float | None = None
    rrf_score: float | None = None
    fusion_rank: int | None = None
    source_status: str = "completed"
    exact_match_hit: bool = False


class SubQueryEvidenceResult(BaseModel):
    sub_query_id: str
    query: str
    status: EvidenceStatus
    evidence_ids: list[str] = Field(default_factory=list)
    missing_reason: str | None = None
    conflict_note: str | None = None


class EvidenceBundle(BaseModel):
    overall_status: EvidenceStatus = EvidenceStatus.NOT_FOUND
    items: list[EvidenceItem] = Field(default_factory=list)
    sub_query_results: list[SubQueryEvidenceResult] = Field(default_factory=list)
    citations: list[dict[str, Any]] = Field(default_factory=list)
    safety_warning: str | None = None


class PipelineRunContext(BaseModel):
    model_config = ConfigDict(frozen=True)

    trace_id: str
    conversation_id: str | None = None
    tenant_scope: str = "default"
    catalog_version: str | None = None
    trusted_backend: bool = False


class QueryState(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True, validate_assignment=True)

    trace_id: Annotated[str, _immutable_guard("trace_id")] = Field(frozen=True)
    conversation_id: Annotated[str | None, _immutable_guard("conversation_id")] = Field(
        default=None, frozen=True
    )
    tenant_scope: Annotated[
        str, _immutable_guard("tenant_scope", initial_default="default")
    ] = Field(default="default", frozen=True)
    conversation_state_version: Annotated[
        int, _immutable_guard("conversation_state_version", initial_default=0)
    ] = Field(default=1, frozen=True)
    catalog_version: Annotated[str | None, _immutable_guard("catalog_version")] = Field(
        default=None, frozen=True
    )
    trusted_backend: Annotated[
        bool, _immutable_guard("trusted_backend", initial_default=False)
    ] = Field(default=False, frozen=True)

    raw_query: str
    normalized_query: str = ""
    folded_query: str = ""
    history: list[dict[str, Any]] = Field(default_factory=list)
    explicit_product_model: str | None = None
    input_status: Literal["valid", "empty", "too_long", "invalid"] = "valid"
    is_prompt_injection: bool = False
    is_unsafe_request: bool = False

    intent: IntentType = IntentType.UNKNOWN
    secondary_intents: list[IntentType] = Field(default_factory=list)
    extracted_brands: list[str] = Field(default_factory=list)
    extracted_models: list[str] = Field(default_factory=list)
    extracted_error_codes: list[str] = Field(default_factory=list)
    extracted_doc_types: list[str] = Field(default_factory=list)
    resolved_from_history: bool = False
    history_ambiguity_flag: bool = False

    resolved_entities: list[EntityResolutionItem] = Field(default_factory=list)
    requires_clarification: bool = False
    clarification_reason: str | None = None
    clarification_candidates: list[str] = Field(default_factory=list)

    confidence: ConfidenceBreakdown = Field(default_factory=ConfidenceBreakdown)
    strategy: QueryStrategy = QueryStrategy.FALLBACK
    requires_retrieval: bool = True
    has_multiple_sub_queries: bool = False

    sub_tasks: list[QuerySubTask] = Field(default_factory=list)
    source_selection_warnings: list[str] = Field(default_factory=list)
    raw_retrieval_results: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    retrieval_errors: dict[str, str] = Field(default_factory=dict)
    evidence_bundle: EvidenceBundle = Field(default_factory=EvidenceBundle)

    tool_logs: list[dict[str, str]] = Field(default_factory=list)
    suggested_action: dict[str, Any] | None = None
    requested_model: str | None = None
    requested_temperature: float | None = None
    model_used: str | None = None
    usage: dict[str, Any] | None = None
    final_answer: str = ""
    response_mode: Literal["template", "llm_stream"] = "llm_stream"
