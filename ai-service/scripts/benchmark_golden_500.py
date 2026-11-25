"""Benchmark the golden 500-case dataset through the real L1-L7 pipeline."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

SERVICE_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = SERVICE_DIR.parent
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

DATASET_PATH = SERVICE_DIR / "tests/eval/golden_dataset_500.jsonl"
REPORT_PATH = ROOT_DIR / "docs/benchmarks/golden_dataset_500_phase3_report.json"
DATASET_NAME = "tests/eval/golden_dataset_500.jsonl"

from app.config import get_settings  # noqa: E402
from app.core.database import engine  # noqa: E402
from app.core.dependencies import get_embedding_service  # noqa: E402
from app.schemas.catalog import DocumentCatalogSnapshot  # noqa: E402
from app.schemas.ticket_metadata import valid_ticket_metadata  # noqa: E402
from app.services.catalog.source_selector import (  # noqa: E402
    select_catalog_sources,
)
from app.services.document_catalog import (  # noqa: E402
    DocumentCatalogCache,
    infer_entry_brand,
)
from app.services.entity_resolution.entity_resolver import (  # noqa: E402
    resolve_entities,
)
from app.services.evidence.citation_builder import (  # noqa: E402
    build_mcp_tool_logs,
    build_ticket_suggestion,
)
from app.services.evidence.evidence_builder import (  # noqa: E402
    build_evidence_items,
)
from app.services.evidence.evidence_validator import (  # noqa: E402
    validate_evidence_bundle,
)
from app.services.orchestration.decision_engine import (  # noqa: E402
    decide_strategy,
)
from app.services.orchestration.state import (  # noqa: E402
    QueryState,
    QueryStrategy,
    RetrievalRequest,
)
from app.services.query_engine.conversation_resolver import (  # noqa: E402
    resolve_conversation_context,
)
from app.services.query_engine.entity_extractor import (  # noqa: E402
    extract_entities,
)
from app.services.query_engine.input_processor import process_input  # noqa: E402
from app.services.query_engine.intent_classifier import (  # noqa: E402
    classify_intent,
)
from app.services.query_engine.query_decomposer import (  # noqa: E402
    decompose_query,
)
from app.services.retrieval.retriever import (  # noqa: E402
    RetrievalBatchOutcome,
    execute_retrieval_requests,
)
from openai import APITimeoutError  # noqa: E402

try:
    from .manual_probe_l1_l7 import _prepare_catalog  # noqa: E402
except ImportError:  # pragma: no cover - direct script execution
    from manual_probe_l1_l7 import _prepare_catalog  # noqa: E402


GROUPS = (
    "input_processing",
    "intent_classification",
    "entity_resolution",
    "conversation_context",
    "query_decomposition",
    "catalog_source_selection",
    "hybrid_retrieval",
    "evidence_validation",
    "response_sse_contract",
    "hitl_ticket_workflow",
    "safety_out_of_domain",
    "integration_resilience",
)
PHASE_GATES = ("G1", "G2", "G3", "G4")
DIFFICULTIES = ("EASY", "MEDIUM", "HARD")
ASSERTION_LAYERS = ("L1", "L2", "L3", "L4", "DecisionEngine", "L5", "L6", "L7", "G4")
G4_PATHS = frozenset({"sse.event_types", "hitl_ticket.status", "resilience.scenario"})
CATALOG_FIXTURE_KEYS = frozenset(
    {
        "catalog_doc_status_override",
        "catalog_state",
        "audit_inconsistent_catalog",
        "tenant_id",
        "catalog_version_bump",
    }
)
RETRY_DELAYS = (1.0, 2.0)
TRANSIENT_EXCEPTIONS = (
    TimeoutError,
    httpx.TimeoutException,
    httpx.ConnectError,
    APITimeoutError,
)


def _resolve_cli_path(value: str | Path) -> Path:
    path = Path(value).expanduser()
    if path.is_absolute():
        return path
    return (Path.cwd() / path).resolve()


def _dataset_label(dataset_path: Path) -> str:
    try:
        return dataset_path.resolve().relative_to(SERVICE_DIR.resolve()).as_posix()
    except ValueError:
        return str(dataset_path)


def load_cases(dataset_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Read and validate the golden JSONL dataset."""
    path = _resolve_cli_path(dataset_path or DATASET_PATH)
    with path.open("r", encoding="utf-8") as handle:
        cases = [json.loads(line) for line in handle if line.strip()]

    if not cases:
        raise SystemExit(f"Expected at least one case in {path}, got none")
    case_ids = [case.get("id") for case in cases]
    if any(not case_id for case_id in case_ids):
        raise SystemExit(f"Every case in {path} must define a non-empty id")
    if len(case_ids) != len(set(case_ids)):
        raise SystemExit(f"Duplicate case id values found in {path}")
    return cases


def _parse_phase_gates(raw: str) -> tuple[str, ...]:
    gates = tuple(
        dict.fromkeys(part.strip().upper() for part in raw.split(",") if part.strip())
    )
    unknown = [gate for gate in gates if gate not in PHASE_GATES]
    if not gates or unknown:
        raise SystemExit(f"Unsupported phase gates: {raw!r}")
    return gates


def _apply(state: QueryState, updates: dict[str, Any]) -> QueryState:
    return state.model_copy(update=updates)


def _unique_names(names: Iterable[Any]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for raw_name in names:
        name = str(raw_name or "").strip()
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(name)
    return result


def _unique_file_names_from_rows(
    results: dict[str, list[dict[str, Any]]],
) -> list[str]:
    names: list[str] = []
    for rows in results.values():
        for row in rows:
            metadata = row.get("metadata") or {}
            names.append(row.get("file_name") or metadata.get("file_name") or "")
    return _unique_names(names)


def _is_transient_text(text: str) -> bool:
    folded = text.casefold()
    return any(
        marker in folded
        for marker in (
            "timeout",
            "connecterror",
            "apiconnectionerror",
            "connection",
            "rate limit",
            "429",
            "503",
        )
    )


async def _retry_delay(tracker: dict[str, int], attempt: int) -> None:
    tracker["count"] += 1
    await asyncio.sleep(RETRY_DELAYS[attempt])


async def _embed_with_retries(
    embedding_service: Any,
    text: str,
    tracker: dict[str, int],
) -> dict[str, Any]:
    for attempt in range(len(RETRY_DELAYS) + 1):
        try:
            return await embedding_service.embed(text)
        except TRANSIENT_EXCEPTIONS:
            if attempt >= len(RETRY_DELAYS):
                raise
            await _retry_delay(tracker, attempt)
    raise RuntimeError("embedding retry loop exhausted")


async def _execute_retrieval_with_retries(
    requests: list[RetrievalRequest],
    *,
    embedding_service: Any,
    tuning: Any,
    tracker: dict[str, int],
) -> RetrievalBatchOutcome:
    for attempt in range(len(RETRY_DELAYS) + 1):
        try:
            outcome = await execute_retrieval_requests(
                requests,
                embedding_service=embedding_service,
                tuning=tuning,
            )
        except TRANSIENT_EXCEPTIONS as exc:
            if attempt >= len(RETRY_DELAYS):
                error = f"{type(exc).__name__}: {exc}"
                return RetrievalBatchOutcome(
                    results={request.sub_query_id: [] for request in requests},
                    errors={request.sub_query_id: error for request in requests},
                )
            await _retry_delay(tracker, attempt)
            continue

        transient_errors = [
            error for error in outcome.errors.values() if _is_transient_text(error)
        ]
        if not transient_errors:
            return outcome
        if attempt >= len(RETRY_DELAYS):
            return outcome
        await _retry_delay(tracker, attempt)

    raise RuntimeError("retrieval retry loop exhausted")


def _conversation_updates(update: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "resolved_from_history": update.resolved_from_history,
        "history_ambiguity_flag": update.history_ambiguity_flag,
        "requires_clarification": update.requires_clarification,
        "clarification_reason": update.clarification_reason,
        "clarification_candidates": update.clarification_candidates,
    }
    if update.extracted_brands or update.extracted_models:
        values["extracted_brands"] = update.extracted_brands
        values["extracted_models"] = update.extracted_models
    if update.extracted_error_codes:
        values["extracted_error_codes"] = update.extracted_error_codes
    if update.intent is not None:
        values["intent"] = update.intent
    return values


def _recompute_snapshot(data: dict[str, Any]) -> DocumentCatalogSnapshot:
    entries = data.get("entries") or []
    data["total_documents"] = len(entries)
    data["retrieval_ready_count"] = sum(
        bool(entry.get("retrieval_ready")) for entry in entries
    )
    data["operational_counts"] = {
        "pending": sum(entry.get("status") == "pending" for entry in entries),
        "processing": sum(entry.get("status") == "processing" for entry in entries),
        "failed": sum(entry.get("status") == "failed" for entry in entries),
    }
    return DocumentCatalogSnapshot.model_validate(data)


def _snapshot_with_status_override(
    snapshot: DocumentCatalogSnapshot,
    overrides: dict[str, str],
) -> DocumentCatalogSnapshot:
    data = snapshot.model_dump(mode="json")
    for entry in data["entries"]:
        new_status = overrides.get(entry["document_id"])
        if new_status is None:
            continue
        entry["status"] = new_status
        entry["retrieval_ready"] = (
            new_status == "completed"
            and int(entry["total_chunks"]) > 0
            and int(entry["indexed_chunks"]) == int(entry["total_chunks"])
        )
    return _recompute_snapshot(data)


def _snapshot_with_version_bump(
    snapshot: DocumentCatalogSnapshot,
) -> DocumentCatalogSnapshot:
    data = snapshot.model_dump(mode="json")
    current = int(str(snapshot.version).removeprefix("txid:"))
    data["version"] = f"txid:{current + 1}"
    return DocumentCatalogSnapshot.model_validate(data)


def _snapshot_with_inconsistent_audit(
    snapshot: DocumentCatalogSnapshot,
) -> DocumentCatalogSnapshot:
    data = snapshot.model_dump(mode="json")
    for entry in data["entries"]:
        brand = str(entry.get("brand") or entry.get("manufacturer") or "").casefold()
        model = str(entry.get("product_model") or "").casefold()
        if brand == "lg" and (not model or model == "t2516dx5g"):
            entry["file_name"] = f"Panasonic_audit_{entry['file_name']}"
            entry["normalized_file_name"] = entry["file_name"].casefold()
            break
    return DocumentCatalogSnapshot.model_validate(data)


async def _catalog_for_case(
    base_cache: DocumentCatalogCache,
    base_snapshot: DocumentCatalogSnapshot,
    fixture: dict[str, Any],
) -> DocumentCatalogCache:
    if not (set(fixture) & CATALOG_FIXTURE_KEYS):
        return base_cache
    if fixture.get("catalog_state") == "unavailable":
        return DocumentCatalogCache()

    snapshot = base_snapshot
    status_overrides = fixture.get("catalog_doc_status_override")
    if isinstance(status_overrides, dict) and status_overrides:
        snapshot = _snapshot_with_status_override(snapshot, status_overrides)
    if fixture.get("audit_inconsistent_catalog"):
        snapshot = _snapshot_with_inconsistent_audit(snapshot)
    if fixture.get("catalog_version_bump"):
        snapshot = _snapshot_with_version_bump(snapshot)
    if snapshot is base_snapshot:
        return base_cache

    cache = DocumentCatalogCache()
    await cache.accept(snapshot)
    return cache


def _schema_valid(
    citations: list[dict[str, Any]],
    safety_warning: str | None,
    suggested_action: dict[str, Any] | None,
    logs: list[dict[str, str]],
) -> dict[str, bool]:
    return {
        "citations": valid_ticket_metadata("citationEvent", {"citations": citations}),
        "safety_warning": safety_warning is None
        or valid_ticket_metadata(
            "safetyWarningEvent", {"safety_warning": safety_warning}
        ),
        "suggested_action": suggested_action is None
        or valid_ticket_metadata("upstreamDraft", suggested_action),
        "mcp_tool_logs": valid_ticket_metadata("mcpToolLogsEvent", {"logs": logs}),
    }


def _selected_document_ids(tasks: Iterable[Any]) -> list[str]:
    ids: list[str] = []
    seen: set[str] = set()
    for task in tasks:
        for document_id in task.selected_document_ids:
            if document_id not in seen:
                seen.add(document_id)
                ids.append(document_id)
    return ids


def _canonical_entity_values(state: QueryState, entity_type: str) -> list[str]:
    values: list[str] = []
    seen: set[str] = set()
    for entity in state.resolved_entities:
        if entity.entity_type != entity_type or not entity.is_confirmed:
            continue
        value = (entity.canonical_value or "").strip()
        if value and value.casefold() not in seen:
            seen.add(value.casefold())
            values.append(value)
    return values


def _expected_entities(case: dict[str, Any]) -> dict[str, Any]:
    return (case.get("expected") or {}).get("entities") or {}


def _expected_brands(case: dict[str, Any]) -> list[str]:
    entities = _expected_entities(case)
    values: list[str] = []
    seen: set[str] = set()
    singular = str(entities.get("brand") or "").strip()
    if singular:
        values.append(singular)
        seen.add(singular.casefold())
    brands = entities.get("brands")
    if isinstance(brands, list):
        for brand in brands:
            value = str(brand or "").strip()
            if value and value.casefold() not in seen:
                seen.add(value.casefold())
                values.append(value)
    return values


def _expected_brand(case: dict[str, Any]) -> str | None:
    brands = _expected_brands(case)
    return brands[0] if brands else None


def _entity_actual(state: QueryState, entity_type: str, expected: Any) -> Any:
    values = _canonical_entity_values(state, entity_type)
    if isinstance(expected, list):
        return values
    if not values:
        return None
    if len(values) == 1:
        return values[0]
    return values


def _resolved_context_model(state: QueryState) -> Any:
    if state.explicit_product_model:
        return state.explicit_product_model
    values = _canonical_entity_values(state, "product_model")
    if not values:
        return None
    if len(values) == 1:
        return values[0]
    return values


def _actual_for_path(  # noqa: C901
    path: str,
    *,
    expected: Any,
    state: QueryState,
    selected_tasks: list[Any],
    retrieval_count: int,
    bundle: Any,
) -> Any:
    if path == "input_validation.status":
        return state.input_status
    if path == "safety.is_prompt_injection":
        return state.is_prompt_injection
    if path == "query_state.intent":
        return state.intent.value
    if path == "resolved_entities.brand":
        return _entity_actual(state, "brand", expected)
    if path == "resolved_entities.brands":
        return _canonical_entity_values(state, "brand")
    if path == "resolved_entities.product_model":
        return _entity_actual(state, "product_model", expected)
    if path == "resolved_entities.product_models":
        return _canonical_entity_values(state, "product_model")
    if path == "resolved_entities.error_code":
        return _entity_actual(state, "error_code", expected)
    if path == "resolved_entities.error_codes":
        return _canonical_entity_values(state, "error_code")
    if path == "resolved_context.product_model":
        return _resolved_context_model(state)
    if path == "decision.strategy":
        return state.strategy.value
    if path == "decomposed_sub_queries.count":
        return len(selected_tasks)
    if path == "selected_document_ids":
        return _selected_document_ids(selected_tasks)
    if path == "retrieval_results.count":
        return retrieval_count
    if path == "evidence_bundle.overall_status":
        return bundle.overall_status.value
    return None


def _norm_intent(value: Any) -> str:
    text = str(value or "").strip().upper()
    if text in {"GREETING", "GENERAL_CHAT"}:
        return "GENERAL_CHAT"
    return text


def _values_equal(path: str, actual: Any, expected: Any) -> bool:
    if path == "query_state.intent":
        return _norm_intent(actual) == _norm_intent(expected)
    if path in {"decision.strategy", "evidence_bundle.overall_status"}:
        return str(actual or "").casefold() == str(expected or "").casefold()
    if isinstance(expected, list) or isinstance(actual, list):
        return actual == expected
    if isinstance(expected, bool) or isinstance(actual, bool):
        return actual is expected
    if isinstance(expected, (int, float)) or isinstance(actual, (int, float)):
        return actual == expected
    return actual == expected


def _values_not_equal(path: str, actual: Any, expected: Any) -> bool:
    return not _values_equal(path, actual, expected)


def _leaked_document_ids(
    document_ids: Iterable[str],
    expected_brands: Iterable[str],
    catalog_index: Any,
) -> list[str]:
    expected = {brand.casefold() for brand in expected_brands if brand}
    if not expected:
        return []
    leaked: list[str] = []
    for document_id in document_ids:
        entry = catalog_index.entries_by_id.get(document_id)
        if entry is None:
            continue
        doc_brand = (infer_entry_brand(entry) or "").strip()
        if doc_brand and doc_brand.casefold() not in expected:
            leaked.append(document_id)
    return leaked


def _assertion_passed(
    *,
    path: str,
    operator: str,
    actual: Any,
    expected: Any,
    expected_brands: list[str],
    catalog_index: Any,
) -> bool:
    if path == "selected_document_ids" and operator == "none_from_other_brand":
        leaked = _leaked_document_ids(actual or [], expected_brands, catalog_index)
        passed = not leaked
        return passed if expected is True else not passed
    if operator == "equals":
        return _values_equal(path, actual, expected)
    if operator == "not_equals":
        return _values_not_equal(path, actual, expected)
    if operator == "contains_all":
        if not isinstance(actual, list) or not isinstance(expected, list):
            return False
        return all(item in actual for item in expected)
    if operator == "gte":
        try:
            return float(actual) >= float(expected)
        except (TypeError, ValueError):
            return False
    return False


def _assertion_result(
    *,
    case: dict[str, Any],
    assertion: dict[str, Any],
    actual: Any,
    catalog_index: Any,
) -> dict[str, Any]:
    layer = str(assertion.get("layer") or "")
    path = str(assertion.get("path") or "")
    operator = str(assertion.get("operator") or "")
    expected = assertion.get("expected")
    expected_brands = _expected_brands(case)
    deferred = layer == "G4" or path in G4_PATHS
    if deferred:
        status = "deferred_to_g4"
        passed: bool | None = None
    else:
        passed = _assertion_passed(
            path=path,
            operator=operator,
            actual=actual,
            expected=expected,
            expected_brands=expected_brands,
            catalog_index=catalog_index,
        )
        status = "passed" if passed else "failed"
    return {
        "layer": layer,
        "path": path,
        "operator": operator,
        "expected": expected,
        "actual": actual,
        "status": status,
        "passed": passed,
        "deferred_to_g4": deferred,
    }


async def run_case(  # noqa: C901
    case: dict[str, Any],
    *,
    settings: Any,
    base_cache: DocumentCatalogCache,
    base_snapshot: DocumentCatalogSnapshot,
    embedding_service: Any,
    retry_tracker: dict[str, int],
) -> dict[str, Any]:
    tuning = settings.pipeline_tuning
    fixture = case.get("test_fixture") or {}
    tenant_scope = str(fixture.get("tenant_id") or "default")
    user_input = case.get("user_input") or {}
    case_cache = await _catalog_for_case(base_cache, base_snapshot, fixture)
    catalog_index = case_cache.get_memory_index()
    state = QueryState(
        trace_id=f"golden-{case['id']}",
        raw_query=str(user_input.get("query") or ""),
        history=list(user_input.get("history") or []),
        explicit_product_model=user_input.get("product_model"),
        tenant_scope=tenant_scope,
        trusted_backend=bool(user_input.get("trusted_backend")),
        catalog_version=catalog_index.version,
    )

    state = _apply(state, process_input(state, max_chars=tuning.max_query_chars))

    extracted = extract_entities(
        state.raw_query,
        state.normalized_query,
        explicit_product_model=state.explicit_product_model,
        catalog_index=catalog_index,
    )
    state = _apply(
        state,
        {
            "extracted_brands": extracted.brands,
            "extracted_models": extracted.models,
            "extracted_error_codes": extracted.error_codes,
            "extracted_doc_types": extracted.doc_types,
        },
    )

    classified = classify_intent(state.normalized_query, extracted)
    state = _apply(
        state,
        {
            "intent": classified.intent,
            "secondary_intents": classified.secondary_intents,
            "confidence": state.confidence.model_copy(
                update={"intent_confidence": classified.confidence}
            ),
        },
    )

    resolution = resolve_conversation_context(
        state,
        history_window=tuning.conversation_history_window,
        catalog_index=catalog_index,
    )
    state = _apply(state, _conversation_updates(resolution))

    state = _apply(state, resolve_entities(state, case_cache, tuning))
    decision = decide_strategy(state, tuning)
    state = _apply(
        state,
        {
            "strategy": decision.strategy,
            "requires_retrieval": decision.requires_retrieval,
            "has_multiple_sub_queries": decision.has_multiple_sub_queries,
        },
    )

    selected_tasks: list[Any] = []
    retrieval_count = 0
    raw_retrieved_files: list[str] = []
    retrieval_errors: dict[str, str] = {}
    bundle = state.evidence_bundle

    if state.requires_retrieval:
        tasks = decompose_query(
            state,
            max_sub_queries=tuning.max_sub_queries,
            catalog_index=catalog_index,
        )
        requests: list[RetrievalRequest] = []
        for task in tasks:
            selection = select_catalog_sources(
                task,
                case_cache,
                tenant_scope=tenant_scope,
                tuning=tuning,
            )
            selected = task.model_copy(
                update={"selected_document_ids": selection.selected_document_ids}
            )
            selected_tasks.append(selected)
            if selected.selected_document_ids:
                requests.append(
                    RetrievalRequest(
                        sub_query_id=selected.sub_query_id,
                        query=selected.query,
                        document_ids=selected.selected_document_ids,
                        brand=selected.brand,
                        product_model=selected.product_model,
                        error_code=selected.error_code,
                        document_types=selected.document_types,
                        include_general_docs=selected.include_general_docs,
                        top_k=tuning.max_chunks_per_subquery,
                    )
                )
        state = _apply(state, {"sub_tasks": selected_tasks})

        if requests:
            outcome = await _execute_retrieval_with_retries(
                requests,
                embedding_service=embedding_service,
                tuning=tuning,
                tracker=retry_tracker,
            )
        else:
            outcome = RetrievalBatchOutcome()
        retrieval_count = sum(len(rows) for rows in outcome.results.values())
        retrieval_errors = dict(outcome.errors)
        raw_retrieved_files = _unique_file_names_from_rows(outcome.results)
        items, raw_warning = build_evidence_items(
            selected_tasks,
            outcome.results,
            tuning,
        )
        bundle, _ = validate_evidence_bundle(
            state,
            items,
            raw_warning,
            tuning,
        )
        state = _apply(state, {"evidence_bundle": bundle})

    suggested = (
        build_ticket_suggestion(state)
        if state.strategy in {QueryStrategy.ACTION_WORKFLOW, QueryStrategy.FALLBACK}
        else None
    )
    if state.requires_retrieval:
        suggested = build_ticket_suggestion(state)
    state = _apply(state, {"suggested_action": suggested})
    logs = build_mcp_tool_logs(state, error_subquery_ids=set(retrieval_errors))
    schema_valid = _schema_valid(
        bundle.citations,
        bundle.safety_warning,
        suggested,
        logs,
    )

    return {
        "state": state,
        "bundle": bundle,
        "selected_tasks": selected_tasks,
        "selected_document_ids": _selected_document_ids(selected_tasks),
        "retrieval_count": retrieval_count,
        "raw_retrieved_files": raw_retrieved_files,
        "retrieval_errors": retrieval_errors,
        "suggested_action": suggested,
        "mcp_tool_logs": logs,
        "schema_valid": schema_valid,
        "catalog_index": catalog_index,
        "fixture_applied": sorted(set(fixture) & CATALOG_FIXTURE_KEYS),
    }


def evaluate_case(  # noqa: C901
    case: dict[str, Any],
    actual: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    state = actual["state"]
    bundle = actual["bundle"]
    catalog_index = actual["catalog_index"]
    expected_brand = _expected_brand(case)
    expected_brands = _expected_brands(case)
    execution_mode = str(case.get("execution_mode") or "pipeline_e2e")
    has_forbidden_brand_assertion = any(
        str(assertion.get("path") or "") == "selected_document_ids"
        and str(assertion.get("operator") or "") == "none_from_other_brand"
        for assertion in case.get("assertions") or []
    )
    assertion_results: list[dict[str, Any]] = []
    alias_mismatches: list[dict[str, Any]] = []
    for assertion in case.get("assertions") or []:
        path = str(assertion.get("path") or "")
        expected = assertion.get("expected")
        actual_value = _actual_for_path(
            path,
            expected=expected,
            state=state,
            selected_tasks=actual["selected_tasks"],
            retrieval_count=actual["retrieval_count"],
            bundle=bundle,
        )
        result = _assertion_result(
            case=case,
            assertion=assertion,
            actual=actual_value,
            catalog_index=catalog_index,
        )
        if (
            path == "query_state.intent"
            and result["status"] == "passed"
            and str(actual_value).upper() != str(expected).upper()
        ):
            alias_mismatches.append(
                {
                    "id": case["id"],
                    "expected": expected,
                    "actual": actual_value,
                    "normalized": _norm_intent(actual_value),
                }
            )
        assertion_results.append(result)

    failed_assertions = [
        {
            "path": result["path"],
            "expected": result["expected"],
            "actual": result["actual"],
            "layer": result["layer"],
            "operator": result["operator"],
        }
        for result in assertion_results
        if result["status"] == "failed"
    ]
    cross_brand_ids = _leaked_document_ids(
        actual["selected_document_ids"],
        expected_brands,
        catalog_index,
    )
    leaked_ids = cross_brand_ids if has_forbidden_brand_assertion else []
    case_result = {
        "id": case["id"],
        "group": case.get("group"),
        "phase_gate": case.get("phase_gate"),
        "difficulty": case.get("difficulty"),
        "label_status": case.get("label_status"),
        "contrastive_pair_id": case.get("contrastive_pair_id"),
        "query": (case.get("user_input") or {}).get("query"),
        "history": (case.get("user_input") or {}).get("history") or [],
        "execution_mode": execution_mode,
        "executable": case.get("phase_gate") != "G4",
        "pipeline_executable": (
            case.get("phase_gate") != "G4" and execution_mode != "infra_unit"
        ),
        "infra_unit": execution_mode == "infra_unit",
        "passed": not failed_assertions,
        "failed_assertions": failed_assertions,
        "assertion_results": assertion_results,
        "actual_intent": state.intent.value,
        "actual_strategy": state.strategy.value,
        "actual_status": bundle.overall_status.value,
        "actual_requires_retrieval": state.requires_retrieval,
        "selected_document_ids": actual["selected_document_ids"],
        "retrieved_files": actual["raw_retrieved_files"],
        "retrieval_errors": actual["retrieval_errors"],
        "schema_valid": actual["schema_valid"],
        "schema_ok": all(bool(value) for value in actual["schema_valid"].values()),
        "forbidden_brand_leak": bool(leaked_ids),
        "expected_brand": expected_brand,
        "expected_brands": expected_brands,
        "leaked_document_ids": leaked_ids,
        "cross_brand_selection": bool(cross_brand_ids),
        "cross_brand_document_ids": cross_brand_ids,
        "fixture_applied": actual["fixture_applied"],
    }
    return case_result, alias_mismatches


def _rate(passed: int, total: int) -> float:
    return round(passed / total, 4) if total else 0.0


def _mean(values: Iterable[float]) -> float:
    values_list = list(values)
    if not values_list:
        return 0.0
    return round(sum(values_list) / len(values_list), 4)


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = (len(ordered) - 1) * fraction
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        return round(ordered[lower], 2)
    weight = rank - lower
    value = ordered[lower] * (1 - weight) + ordered[upper] * weight
    return round(value, 2)


def _case_stats(group: list[dict[str, Any]]) -> dict[str, Any]:
    passed = sum(1 for result in group if result["passed"])
    deferred = sum(
        1
        for result in group
        for assertion in result["assertion_results"]
        if assertion["deferred_to_g4"]
    )
    return {
        "total": len(group),
        "executable": sum(1 for result in group if result["executable"]),
        "passed": passed,
        "failed": len(group) - passed,
        "pass_rate": _rate(passed, len(group)),
        "deferred_assertions": deferred,
    }


def _complete_contrastive_pairs(
    all_cases: list[dict[str, Any]],
    selected_ids: set[str],
) -> dict[str, list[str]]:
    pairs: dict[str, list[str]] = defaultdict(list)
    for case in all_cases:
        pair_id = case.get("contrastive_pair_id")
        if pair_id:
            pairs[str(pair_id)].append(case["id"])
    return {
        pair_id: ids
        for pair_id, ids in pairs.items()
        if set(ids).issubset(selected_ids)
    }


def build_report(  # noqa: C901
    all_cases: list[dict[str, Any]],
    cases: list[dict[str, Any]],
    results: list[dict[str, Any]],
    *,
    catalog_inventory: dict[str, Any],
    embedding_info: dict[str, Any],
    transient_retries: int,
    alias_mismatches: list[dict[str, Any]],
    dataset_name: str,
) -> dict[str, Any]:
    """Aggregate case and assertion results into the final JSON report."""
    total = len(results)
    result_by_id = {result["id"]: result for result in results}
    executable = [result for result in results if result["executable"]]
    pipeline_e2e = [
        result for result in executable if result["execution_mode"] == "pipeline_e2e"
    ]
    infra_unit = [
        result for result in executable if result["execution_mode"] == "infra_unit"
    ]
    verified = [result for result in executable if result["label_status"] == "verified"]
    needs_review = [
        result
        for result in executable
        if result["label_status"] == "needs_human_review"
    ]
    deferred_assertions = sum(
        1
        for result in results
        for assertion in result["assertion_results"]
        if assertion["deferred_to_g4"]
    )

    pair_members = _complete_contrastive_pairs(
        all_cases,
        {result["id"] for result in results},
    )
    pair_passed = sum(
        1
        for ids in pair_members.values()
        if all(result_by_id[case_id]["passed"] for case_id in ids)
    )

    forbidden_leak_count = sum(
        1 for result in results if result["forbidden_brand_leak"]
    )
    cross_brand_selection_count = sum(
        1 for result in results if result["cross_brand_selection"]
    )
    forbidden_leak_cases = [
        {
            "id": result["id"],
            "group": result["group"],
            "execution_mode": result["execution_mode"],
            "expected_brand": result["expected_brand"],
            "expected_brands": result["expected_brands"],
            "selected_document_ids": result["selected_document_ids"],
            "leaked_document_ids": result["leaked_document_ids"],
        }
        for result in results
        if result["forbidden_brand_leak"]
    ]
    cross_brand_selection_cases = [
        {
            "id": result["id"],
            "group": result["group"],
            "execution_mode": result["execution_mode"],
            "expected_brand": result["expected_brand"],
            "expected_brands": result["expected_brands"],
            "selected_document_ids": result["selected_document_ids"],
            "cross_brand_document_ids": result["cross_brand_document_ids"],
        }
        for result in results
        if result["cross_brand_selection"]
    ]
    retrieval_error_count = sum(1 for result in results if result["retrieval_errors"])
    schema_valid_count = sum(1 for result in results if result["schema_ok"])

    summary = {
        "g1_g3_executable_cases": len(executable),
        "g1_g3_passed": sum(1 for result in executable if result["passed"]),
        "g1_g3_pass_rate": _rate(
            sum(1 for result in executable if result["passed"]),
            len(executable),
        ),
        "pipeline_e2e_g1_g3_total": len(pipeline_e2e),
        "pipeline_e2e_g1_g3_passed": sum(
            1 for result in pipeline_e2e if result["passed"]
        ),
        "pipeline_e2e_g1_g3_pass_rate": _rate(
            sum(1 for result in pipeline_e2e if result["passed"]),
            len(pipeline_e2e),
        ),
        "infra_unit_g1_g3_total": len(infra_unit),
        "infra_unit_g1_g3_passed": sum(1 for result in infra_unit if result["passed"]),
        "infra_unit_g1_g3_pass_rate": _rate(
            sum(1 for result in infra_unit if result["passed"]),
            len(infra_unit),
        ),
        "infra_unit_cases_total": sum(
            1 for result in results if result["execution_mode"] == "infra_unit"
        ),
        "verified_only_g1_g3_total": len(verified),
        "verified_only_g1_g3_passed": sum(1 for result in verified if result["passed"]),
        "verified_only_g1_g3_pass_rate": _rate(
            sum(1 for result in verified if result["passed"]),
            len(verified),
        ),
        "needs_human_review_g1_g3_total": len(needs_review),
        "needs_human_review_g1_g3_passed": sum(
            1 for result in needs_review if result["passed"]
        ),
        "needs_human_review_g1_g3_pass_rate": _rate(
            sum(1 for result in needs_review if result["passed"]),
            len(needs_review),
        ),
        "g4_deferred_cases": sum(
            1 for result in results if result["phase_gate"] == "G4"
        ),
        "g4_deferred_assertions": deferred_assertions,
        "contrastive_pairs_total": len(pair_members),
        "contrastive_pairs_passed": pair_passed,
        "contrastive_pair_consistency_rate": _rate(
            pair_passed,
            len(pair_members),
        ),
        "forbidden_brand_leak_count": forbidden_leak_count,
        "cross_brand_selection_count": cross_brand_selection_count,
        "schema_valid_rate": _rate(schema_valid_count, total),
        "retrieval_error_count": retrieval_error_count,
    }

    by_phase_gate: dict[str, dict[str, Any]] = {}
    for phase_gate in PHASE_GATES:
        group = [result for result in results if result["phase_gate"] == phase_gate]
        by_phase_gate[phase_gate] = _case_stats(group)

    by_group: dict[str, dict[str, Any]] = {}
    for group_name in GROUPS:
        group = [result for result in results if result["group"] == group_name]
        by_group[group_name] = _case_stats(group)

    by_execution_mode: dict[str, dict[str, Any]] = {}
    for execution_mode in ("pipeline_e2e", "infra_unit"):
        group = [
            result for result in results if result["execution_mode"] == execution_mode
        ]
        by_execution_mode[execution_mode] = _case_stats(group)

    by_difficulty: dict[str, dict[str, Any]] = {}
    for difficulty in DIFFICULTIES:
        group = [result for result in results if result["difficulty"] == difficulty]
        by_difficulty[difficulty] = _case_stats(group)

    by_assertion_layer: dict[str, dict[str, Any]] = {}
    for layer in ASSERTION_LAYERS:
        layer_results = [
            assertion
            for result in results
            for assertion in result["assertion_results"]
            if assertion["layer"] == layer
        ]
        deferred = sum(1 for assertion in layer_results if assertion["deferred_to_g4"])
        evaluated = len(layer_results) - deferred
        passed = sum(
            1 for assertion in layer_results if assertion["status"] == "passed"
        )
        by_assertion_layer[layer] = {
            "total": len(layer_results),
            "passed": passed,
            "failed": sum(
                1 for assertion in layer_results if assertion["status"] == "failed"
            ),
            "deferred_to_g4": deferred,
            "pass_rate": _rate(passed, evaluated) if evaluated else None,
        }

    latencies = [float(result["latency_ms"]) for result in results]
    latency_ms = {
        "p50": _percentile(latencies, 0.50),
        "p95": _percentile(latencies, 0.95),
        "max": round(max(latencies), 2) if latencies else 0.0,
        "mean": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
    }

    clusters: dict[tuple[str, str, str, tuple[str, ...]], list[str]] = {}
    for result in executable:
        if result["passed"]:
            continue
        key = (
            str(result["group"]),
            str(result["phase_gate"]),
            str(result["execution_mode"]),
            tuple(assertion["path"] for assertion in result["failed_assertions"]),
        )
        clusters.setdefault(key, []).append(result["id"])
    failure_clusters = [
        {
            "group": key[0],
            "phase_gate": key[1],
            "execution_mode": key[2],
            "failed_paths": list(key[3]),
            "count": len(case_ids),
            "sample_ids": case_ids[:5],
        }
        for key, case_ids in clusters.items()
    ]
    failure_clusters.sort(
        key=lambda item: (
            -item["count"],
            item["group"],
            item["phase_gate"],
            item["execution_mode"],
            item["failed_paths"],
        )
    )

    failed_cases = [
        {
            "id": result["id"],
            "group": result["group"],
            "phase_gate": result["phase_gate"],
            "execution_mode": result["execution_mode"],
            "label_status": result["label_status"],
            "query": result["query"],
            "failed_assertions": result["failed_assertions"],
            "actual_intent": result["actual_intent"],
            "actual_strategy": result["actual_strategy"],
            "actual_status": result["actual_status"],
            "selected_document_ids": result["selected_document_ids"],
            "retrieved_files": result["retrieved_files"],
        }
        for result in executable
        if not result["passed"]
    ]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "dataset": dataset_name,
        "total_cases": total,
        "catalog_inventory": catalog_inventory,
        "embedding_mode": "default",
        "embedding": embedding_info,
        "transient_retries": transient_retries,
        "summary": summary,
        "by_phase_gate": by_phase_gate,
        "by_group": by_group,
        "by_execution_mode": by_execution_mode,
        "by_assertion_layer": by_assertion_layer,
        "by_difficulty": by_difficulty,
        "latency_ms": latency_ms,
        "failure_clusters": failure_clusters,
        "failed_cases": failed_cases,
        "forbidden_brand_leak_cases": forbidden_leak_cases,
        "cross_brand_selection_cases": cross_brand_selection_cases,
        "enum_alias_mismatches": alias_mismatches,
    }


def _print_table(
    title: str,
    headers: list[str],
    rows: list[list[Any]],
) -> None:
    print(f"\n{title}")
    widths = [len(header) for header in headers]
    for row in rows:
        for index, value in enumerate(row):
            widths[index] = max(widths[index], len(str(value)))
    print(
        " | ".join(header.ljust(widths[index]) for index, header in enumerate(headers))
    )
    print("-+-".join("-" * width for width in widths))
    for row in rows:
        print(
            " | ".join(
                str(value).ljust(widths[index]) for index, value in enumerate(row)
            )
        )


def print_report(report: dict[str, Any]) -> None:
    print("\nSummary")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))

    phase_rows = [
        [
            phase_gate,
            stats["total"],
            stats["executable"],
            stats["passed"],
            stats["pass_rate"],
            stats["deferred_assertions"],
        ]
        for phase_gate, stats in report["by_phase_gate"].items()
    ]
    _print_table(
        "by_phase_gate",
        [
            "phase_gate",
            "total",
            "executable",
            "passed",
            "pass_rate",
            "deferred",
        ],
        phase_rows,
    )

    group_rows = [
        [
            group,
            stats["total"],
            stats["passed"],
            stats["failed"],
            stats["pass_rate"],
            stats["deferred_assertions"],
        ]
        for group, stats in report["by_group"].items()
    ]
    _print_table(
        "by_group",
        ["group", "total", "passed", "failed", "pass_rate", "deferred"],
        group_rows,
    )

    execution_rows = [
        [
            execution_mode,
            stats["total"],
            stats["executable"],
            stats["passed"],
            stats["failed"],
            stats["pass_rate"],
            stats["deferred_assertions"],
        ]
        for execution_mode, stats in report["by_execution_mode"].items()
    ]
    _print_table(
        "by_execution_mode",
        [
            "execution_mode",
            "total",
            "executable",
            "passed",
            "failed",
            "pass_rate",
            "deferred",
        ],
        execution_rows,
    )

    layer_rows = [
        [
            layer,
            stats["total"],
            stats["passed"],
            stats["failed"],
            stats["deferred_to_g4"],
            stats["pass_rate"],
        ]
        for layer, stats in report["by_assertion_layer"].items()
    ]
    _print_table(
        "by_assertion_layer",
        [
            "layer",
            "total",
            "passed",
            "failed",
            "deferred",
            "pass_rate",
        ],
        layer_rows,
    )

    print(
        "\ncontrastive_pair_consistency_rate="
        f"{report['summary']['contrastive_pair_consistency_rate']} "
        f"({report['summary']['contrastive_pairs_passed']}/"
        f"{report['summary']['contrastive_pairs_total']})"
    )
    print("\nlatency_ms")
    print(json.dumps(report["latency_ms"], ensure_ascii=False, indent=2))
    print(f"\ntransient_retries={report['transient_retries']}")

    print("\nTop failure clusters")
    for cluster in report["failure_clusters"][:12]:
        case_ids = ", ".join(cluster["sample_ids"])
        paths = ", ".join(cluster["failed_paths"])
        print(
            f"- count={cluster['count']} "
            f"group={cluster['group']} "
            f"gate={cluster['phase_gate']} "
            f"mode={cluster['execution_mode']} "
            f"paths=[{paths}] cases={case_ids}"
        )


async def run_benchmark(
    *,
    dataset_path: str | Path | None = None,
    output_path: str | Path | None = None,
    phase_gates_raw: str = "G1,G2,G3,G4",
) -> dict[str, Any]:
    """Execute the selected golden cases and write the JSON report."""
    settings = get_settings()
    resolved_dataset = _resolve_cli_path(dataset_path or DATASET_PATH)
    resolved_output = _resolve_cli_path(output_path or REPORT_PATH)
    phase_gates = _parse_phase_gates(phase_gates_raw)
    all_cases = load_cases(resolved_dataset)
    cases = [case for case in all_cases if case.get("phase_gate") in phase_gates]
    if not cases:
        raise SystemExit("No cases match the selected --phase-gates filter")
    print(
        f"Cases: {len(cases)}/{len(all_cases)} selected; "
        f"phase_gates={','.join(phase_gates)}"
    )

    embedding_service = None
    retry_tracker = {"count": 0}
    try:
        base_cache = await _prepare_catalog(settings)
        base_snapshot = await base_cache.get_catalog()
        if base_snapshot is None or not base_snapshot.entries:
            raise SystemExit("Catalog loaded no documents")
        if base_snapshot.retrieval_ready_count <= 0:
            raise SystemExit("Catalog has 0 retrieval-ready documents")
        base_index = base_cache.get_memory_index()
        doc_types = Counter(entry.doc_type for entry in base_snapshot.entries)
        catalog_inventory = {
            "version": base_snapshot.version,
            "documents": len(base_snapshot.entries),
            "retrieval_ready_documents": base_snapshot.retrieval_ready_count,
            "brands": sorted(base_index.brands_set),
            "models": sorted(base_index.models_set),
            "doc_types": dict(sorted(doc_types.items())),
        }
        print(
            f"Catalog: {len(base_snapshot.entries)} documents; "
            f"ready={base_snapshot.retrieval_ready_count}; "
            f"brands={len(base_index.brands_set)}; "
            f"models={len(base_index.models_set)}"
        )

        embedding_service = get_embedding_service()
        smoke = await _embed_with_retries(
            embedding_service,
            "golden benchmark smoke test",
            retry_tracker,
        )
        vectors = smoke.get("embedding") or []
        if not vectors or not vectors[0]:
            raise SystemExit("Embedding smoke test returned no vectors")
        embedding_info = {
            "provider": settings.embedding_provider,
            "model": smoke.get("model"),
            "dimensions": smoke.get("dimensions"),
        }
        print(
            f"Embedding: {settings.embedding_provider}/"
            f"{smoke.get('model')} dimensions={smoke.get('dimensions')}"
        )

        results: list[dict[str, Any]] = []
        alias_mismatches: list[dict[str, Any]] = []
        for position, case in enumerate(cases, start=1):
            started = time.perf_counter()
            actual = await run_case(
                case,
                settings=settings,
                base_cache=base_cache,
                base_snapshot=base_snapshot,
                embedding_service=embedding_service,
                retry_tracker=retry_tracker,
            )
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            result, case_alias_mismatches = evaluate_case(case, actual)
            result["latency_ms"] = latency_ms
            results.append(result)
            alias_mismatches.extend(case_alias_mismatches)
            if position % 10 == 0 or position == len(cases):
                executable_passed = sum(
                    1 for item in results if item["executable"] and item["passed"]
                )
                executable_total = sum(1 for item in results if item["executable"])
                print(
                    f"Processed {position}/{len(cases)} cases; "
                    f"g1_g3_passed={executable_passed}/"
                    f"{executable_total}"
                )

        report = build_report(
            all_cases,
            cases,
            results,
            catalog_inventory=catalog_inventory,
            embedding_info=embedding_info,
            transient_retries=retry_tracker["count"],
            alias_mismatches=alias_mismatches,
            dataset_name=_dataset_label(resolved_dataset),
        )
        resolved_output.parent.mkdir(parents=True, exist_ok=True)
        resolved_output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(
            f"\nReport: {resolved_output} "
            f"({report['summary']['g1_g3_passed']}/"
            f"{report['summary']['g1_g3_executable_cases']} G1-G3 passed)"
        )
        print_report(report)
        return report
    finally:
        await engine.dispose()
        if embedding_service is not None:
            close = getattr(embedding_service, "close", None)
            if close is not None:
                try:
                    await close()
                except Exception:
                    pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset",
        default=str(DATASET_PATH),
        help="Golden JSONL dataset (default: the 500-case golden dataset).",
    )
    parser.add_argument(
        "--output",
        default=str(REPORT_PATH),
        help="JSON report destination (default: docs/benchmarks report).",
    )
    parser.add_argument(
        "--phase-gates",
        default="G1,G2,G3,G4",
        help="Comma-separated phase gates to execute (default: all).",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    asyncio.run(
        run_benchmark(
            dataset_path=args.dataset,
            output_path=args.output,
            phase_gates_raw=args.phase_gates,
        )
    )


if __name__ == "__main__":
    main()
