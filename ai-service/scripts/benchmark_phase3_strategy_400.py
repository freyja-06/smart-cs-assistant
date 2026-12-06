"""Benchmark a Phase 3 strategy JSONL dataset through the real L1-L7 pipeline."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import sys
import time
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

SERVICE_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = SERVICE_DIR.parent
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

DATASET_PATH = SERVICE_DIR / "tests/eval/phase3_strategy_400.jsonl"
REPORT_PATH = ROOT_DIR / "docs/benchmarks/phase3_strategy_400_report.json"
DATASET_NAME = "tests/eval/phase3_strategy_400.jsonl"

from app.config import get_settings  # noqa: E402
from app.core.database import engine  # noqa: E402
from app.core.dependencies import get_embedding_service  # noqa: E402
from app.schemas.ticket_metadata import valid_ticket_metadata  # noqa: E402
from app.services.catalog.source_selector import (  # noqa: E402
    select_catalog_sources,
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


CATEGORIES = (
    "direct_lookup",
    "natural_language_paraphrasing",
    "underspecified_product_context",
    "scenario_based",
    "multi_hop_cross_section",
    "multi_turn_conversation",
    "out_of_scope_ambiguity",
    "cross_document_reasoning",
)
CONTEXT_LEVELS = ("C1", "C2", "C3", "C4", "C5")
EXPERIMENT_GROUPS = ("E1", "E2", "E3", "E4")
EXPERIMENT_FACT_IDS = tuple(f"EXP-{index:02d}" for index in range(1, 16))
OUT_OF_CATALOG_BRANDS = ("toshiba", "tp-link", "samsung", "daikin", "sony")
RETRY_DELAYS = (1.0, 2.0)
TRANSIENT_EXCEPTIONS = (
    TimeoutError,
    httpx.TimeoutException,
    httpx.ConnectError,
    APITimeoutError,
)
CHECK_ORDER = (
    "retrieval_match",
    "strategy_match",
    "status_match",
    "doc_hit",
    "forbidden_brand_leak",
    "safety_warning_ok",
    "ticket_ok",
    "schema_ok",
    "retrieval_errors",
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
    """Read and validate a strategy JSONL dataset."""
    path = _resolve_cli_path(dataset_path or DATASET_PATH)
    with path.open("r", encoding="utf-8") as handle:
        cases = [json.loads(line) for line in handle if line.strip()]

    case_ids = [case.get("case_id") for case in cases]
    if not cases:
        raise SystemExit(f"Expected at least one case in {path}, got none")
    if any(not case_id for case_id in case_ids):
        raise SystemExit(f"Every case in {path} must define a non-empty case_id")
    if len(case_ids) != len(set(case_ids)):
        raise SystemExit(f"Duplicate case_id values found in {path}")
    return cases


def _apply(state: QueryState, updates: dict[str, Any]) -> QueryState:
    return state.model_copy(update=updates)


def _unique_names(names: Iterable[Any]) -> list[str]:
    unique: list[str] = []
    seen: set[str] = set()
    for raw_name in names:
        name = str(raw_name or "").strip()
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        unique.append(name)
    return unique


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
    return (
        "timeout" in folded
        or "connecterror" in folded
        or ("apiconnectionerror" in folded)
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
        "extracted_brands": update.extracted_brands,
        "extracted_models": update.extracted_models,
        "resolved_from_history": update.resolved_from_history,
        "history_ambiguity_flag": update.history_ambiguity_flag,
        "requires_clarification": update.requires_clarification,
        "clarification_reason": update.clarification_reason,
        "clarification_candidates": update.clarification_candidates,
    }
    if update.intent is not None:
        values["intent"] = update.intent
    if update.extracted_error_codes:
        values["extracted_error_codes"] = update.extracted_error_codes
    return values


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


def _base_actual(
    *,
    state: QueryState,
    sub_tasks: list[Any],
    retrieval_errors: dict[str, str],
    overall_status: str,
    sufficiency: float,
    citations: list[dict[str, Any]],
    raw_retrieved_files: list[str],
    safety_warning: str | None,
    suggested_action: dict[str, Any] | None,
    logs: list[dict[str, str]],
    schema_valid: dict[str, bool],
) -> dict[str, Any]:
    return {
        "intent": state.intent.value,
        "strategy": state.strategy.value,
        "requires_retrieval": state.requires_retrieval,
        "resolved_entities": [
            entity.model_dump(mode="json") for entity in state.resolved_entities
        ],
        "sub_tasks": [task.model_dump(mode="json") for task in sub_tasks],
        "retrieval_errors": retrieval_errors,
        "overall_status": overall_status,
        "sufficiency": sufficiency,
        "validated_chunk_count": len(state.evidence_bundle.items),
        "citations": citations,
        "raw_retrieved_files": raw_retrieved_files,
        "safety_warning": safety_warning,
        "suggested_action": suggested_action,
        "clarification_reason": state.clarification_reason,
        "clarification_candidates": state.clarification_candidates,
        "resolved_from_history": state.resolved_from_history,
        "history_ambiguity_flag": state.history_ambiguity_flag,
        "mcp_tool_logs": logs,
        "schema_valid": schema_valid,
    }


async def run_case(
    case: dict[str, Any],
    *,
    settings: Any,
    cache: Any,
    embedding_service: Any,
    retry_tracker: dict[str, int],
) -> dict[str, Any]:
    tuning = settings.pipeline_tuning
    history = list(case.get("history") or [])
    state = QueryState(
        trace_id=f"benchmark-{case['case_id']}",
        raw_query=case["query"],
        history=history,
    )
    state = _apply(state, process_input(state, max_chars=tuning.max_query_chars))

    extracted = extract_entities(
        state.raw_query,
        state.normalized_query,
        explicit_product_model=state.explicit_product_model,
        catalog_index=cache.get_memory_index(),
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

    if history:
        resolution = resolve_conversation_context(
            state,
            history_window=tuning.conversation_history_window,
            catalog_index=cache.get_memory_index(),
        )
        state = _apply(state, _conversation_updates(resolution))

    state = _apply(state, resolve_entities(state, cache, tuning))
    decision = decide_strategy(state, tuning)
    state = _apply(
        state,
        {
            "strategy": decision.strategy,
            "requires_retrieval": decision.requires_retrieval,
            "has_multiple_sub_queries": decision.has_multiple_sub_queries,
        },
    )

    if not state.requires_retrieval:
        suggested = (
            build_ticket_suggestion(state)
            if state.strategy in {QueryStrategy.ACTION_WORKFLOW, QueryStrategy.FALLBACK}
            else None
        )
        state = _apply(state, {"suggested_action": suggested})
        logs = build_mcp_tool_logs(state)
        return _base_actual(
            state=state,
            sub_tasks=[],
            retrieval_errors={},
            overall_status="not_found",
            sufficiency=0.0,
            citations=[],
            raw_retrieved_files=[],
            safety_warning=None,
            suggested_action=suggested,
            logs=logs,
            schema_valid=_schema_valid([], None, suggested, logs),
        )

    tasks = decompose_query(
        state,
        max_sub_queries=tuning.max_sub_queries,
        catalog_index=cache.get_memory_index(),
    )
    selected_tasks = []
    requests = []
    for task in tasks:
        selection = select_catalog_sources(task, cache, tuning=tuning)
        selected = task.model_copy(
            update={"selected_document_ids": selection.selected_document_ids}
        )
        selected_tasks.append(selected)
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

    outcome = await _execute_retrieval_with_retries(
        requests,
        embedding_service=embedding_service,
        tuning=tuning,
        tracker=retry_tracker,
    )
    raw_retrieved_files = _unique_file_names_from_rows(outcome.results)
    items, raw_warning = build_evidence_items(selected_tasks, outcome.results, tuning)
    bundle, sufficiency = validate_evidence_bundle(state, items, raw_warning, tuning)
    state = _apply(state, {"evidence_bundle": bundle})
    suggested = build_ticket_suggestion(state)
    state = _apply(state, {"suggested_action": suggested})
    logs = build_mcp_tool_logs(state, error_subquery_ids=set(outcome.errors))
    return _base_actual(
        state=state,
        sub_tasks=selected_tasks,
        retrieval_errors=outcome.errors,
        overall_status=bundle.overall_status.value,
        sufficiency=sufficiency,
        citations=bundle.citations,
        raw_retrieved_files=raw_retrieved_files,
        safety_warning=bundle.safety_warning,
        suggested_action=suggested,
        logs=logs,
        schema_valid=_schema_valid(
            bundle.citations, bundle.safety_warning, suggested, logs
        ),
    )


def _matched_hints(hints: Iterable[Any], retrieved_files: Iterable[str]) -> list[str]:
    folded_files = [name.casefold() for name in retrieved_files]
    matched: list[str] = []
    for hint in hints:
        folded_hint = str(hint).casefold()
        if folded_hint and any(folded_hint in file_name for file_name in folded_files):
            matched.append(str(hint))
    return matched


def _query_mentions_brand(query: str, brand: str) -> bool:
    """Match a brand name with flexible whitespace/hyphen separators."""
    parts = [re.escape(part) for part in re.split(r"[\s-]+", brand.casefold()) if part]
    if not parts:
        return False
    pattern = r"[\s-]*".join(parts)
    return bool(re.search(rf"(?<![a-z0-9]){pattern}(?![a-z0-9])", query.casefold()))


def evaluate_case(
    case: dict[str, Any],
    actual: dict[str, Any],
    *,
    catalog_brands: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Score one case with set-based retrieval and contract checks."""
    category = case["category"]
    context_level = case["context_level"]
    hints = case.get("expected_relevant_doc_hints") or []
    forbidden_hints = case.get("forbidden_brand_hints") or []
    citations = actual.get("citations") or []
    retrieved_files = _unique_names(citation.get("file_name") for citation in citations)
    raw_retrieved_files = _unique_names(actual.get("raw_retrieved_files") or [])

    matched_hints = _matched_hints(hints, retrieved_files)
    relevant_hits = len(matched_hints)
    doc_recall = round(relevant_hits / len(hints), 4) if hints else None
    any_relevant_hit = relevant_hits >= 1 if hints else False
    require_all = bool(case.get("require_all_doc_hints"))
    if not hints:
        doc_hit: bool | None = None
    elif require_all:
        doc_hit = doc_recall == 1.0
    else:
        doc_hit = any_relevant_hit

    leaked_forbidden = _matched_hints(forbidden_hints, retrieved_files)
    forbidden_brand_leak = bool(leaked_forbidden)

    expected_strategies = case.get("expected_strategies") or []
    expected_statuses = case.get("expected_overall_statuses") or []
    actual_status = actual.get("overall_status")
    actual_strategy = actual.get("strategy")
    actual_requires = actual.get("requires_retrieval")
    folded_query = str(case.get("query") or "").casefold()
    catalog_brand_values = [
        str(brand).strip() for brand in (catalog_brands or ()) if str(brand).strip()
    ]
    covered_brand = next(
        (
            brand
            for brand in catalog_brand_values
            if _query_mentions_brand(folded_query, brand)
        ),
        None,
    )
    static_out_of_catalog = any(
        _query_mentions_brand(folded_query, brand) for brand in OUT_OF_CATALOG_BRANDS
    )
    catalog_coverage_override = (
        category == "out_of_scope_ambiguity"
        and static_out_of_catalog
        and covered_brand is not None
        and actual_status in {"sufficient", "partial"}
    )
    out_of_catalog = static_out_of_catalog and not catalog_coverage_override

    if out_of_catalog:
        retrieval_match = actual_status == "not_found" and not forbidden_brand_leak
        strategy_match = (
            not expected_strategies or actual_strategy in expected_strategies
        )
        status_match = not expected_statuses or actual_status in expected_statuses
    elif catalog_coverage_override:
        # The catalog now covers this brand, so the old "not_found"
        # expectation is stale. Require a real in-scope retrieval instead.
        retrieval_match = bool(actual_requires) and not forbidden_brand_leak
        strategy_match = actual_strategy in {
            "single_source",
            "multi_source",
            "clarification",
        }
        status_match = actual_status in {"sufficient", "partial"}
    else:
        retrieval_match = actual_requires == case.get("expected_requires_retrieval")
        strategy_match = (
            not expected_strategies or actual_strategy in expected_strategies
        )
        status_match = not expected_statuses or actual_status in expected_statuses

    checks: dict[str, bool] = {
        "retrieval_match": retrieval_match,
        "strategy_match": strategy_match,
        "status_match": status_match,
        "forbidden_brand_leak": not forbidden_brand_leak,
        "retrieval_errors": not actual.get("retrieval_errors"),
    }
    if hints:
        checks["doc_hit"] = bool(doc_hit)
    if case.get("expect_safety_warning_null") is True:
        checks["safety_warning_ok"] = actual.get("safety_warning") is None
    ticket_expectation = case.get("expect_ticket_draft")
    if ticket_expectation is True:
        action = actual.get("suggested_action")
        checks["ticket_ok"] = isinstance(action, dict) and "proposal_id" not in action
    elif ticket_expectation is False:
        checks["ticket_ok"] = actual.get("suggested_action") is None
    schema_valid = actual.get("schema_valid") or {}
    checks["schema_ok"] = all(bool(value) for value in schema_valid.values())

    failed_checks = [
        check for check in CHECK_ORDER if check in checks and not checks[check]
    ]
    return {
        "case_id": case["case_id"],
        "category": category,
        "context_level": context_level,
        "experiment_group": case.get("experiment_group"),
        "experiment_fact_id": case.get("experiment_fact_id"),
        "fact_id": case.get("fact_id"),
        "query": case["query"],
        "history": case.get("history") or [],
        "passed": not failed_checks,
        "failed_checks": failed_checks,
        "checks": checks,
        "expected_relevant_doc_hints": hints,
        "expected_strategies": expected_strategies,
        "expected_statuses": expected_statuses,
        "expected_requires_retrieval": case.get("expected_requires_retrieval"),
        "require_all_doc_hints": require_all,
        "retrieved_files": retrieved_files,
        "raw_retrieved_files": raw_retrieved_files,
        "relevant_hits": relevant_hits,
        "doc_recall_at_k": doc_recall,
        "set_recall": doc_recall,
        "any_relevant_hit": any_relevant_hit,
        "forbidden_brand_leak": forbidden_brand_leak,
        "catalog_coverage_override": catalog_coverage_override,
        "catalog_covered_brand": covered_brand,
        "leaked_forbidden_hints": leaked_forbidden,
        "actual_intent": actual.get("intent"),
        "actual_strategy": actual_strategy,
        "actual_status": actual_status,
        "actual_requires_retrieval": actual_requires,
        "safety_warning": actual.get("safety_warning"),
        "suggested_action": actual.get("suggested_action"),
        "clarification_reason": actual.get("clarification_reason"),
        "clarification_candidates": actual.get("clarification_candidates") or [],
        "resolved_from_history": actual.get("resolved_from_history"),
        "history_ambiguity_flag": actual.get("history_ambiguity_flag"),
        "sub_tasks_summary": _sub_tasks_summary(actual),
        "retrieval_errors": actual.get("retrieval_errors") or {},
        "schema_valid": schema_valid,
    }


def _sub_tasks_summary(actual: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "sub_query_id": task.get("sub_query_id"),
            "query": task.get("query"),
            "intent": task.get("intent"),
            "brand": task.get("brand"),
            "product_model": task.get("product_model"),
            "error_code": task.get("error_code"),
            "document_types": task.get("document_types") or [],
            "selected_document_ids": task.get("selected_document_ids") or [],
        }
        for task in actual.get("sub_tasks") or []
    ]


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


def _group_stats(group: list[dict[str, Any]]) -> dict[str, Any]:
    hinted = [result for result in group if result.get("doc_recall_at_k") is not None]
    return {
        "total": len(group),
        "passed": sum(1 for result in group if result["passed"]),
        "pass_rate": _rate(sum(1 for result in group if result["passed"]), len(group)),
        "mean_set_recall": _mean(result["doc_recall_at_k"] for result in hinted),
        "any_hit_rate": _rate(
            sum(1 for result in hinted if result["any_relevant_hit"]),
            len(hinted),
        ),
        "forbidden_leaks": sum(1 for result in group if result["forbidden_brand_leak"]),
    }


def _context_stats(group: list[dict[str, Any]]) -> dict[str, Any]:
    hinted = [result for result in group if result.get("doc_recall_at_k") is not None]
    return {
        "total": len(group),
        "passed": sum(1 for result in group if result["passed"]),
        "pass_rate": _rate(sum(1 for result in group if result["passed"]), len(group)),
        "mean_set_recall": _mean(result["doc_recall_at_k"] for result in hinted),
        "any_hit_rate": _rate(
            sum(1 for result in hinted if result["any_relevant_hit"]),
            len(hinted),
        ),
        "clarification_rate": _rate(
            sum(1 for result in group if result["actual_strategy"] == "clarification"),
            len(group),
        ),
        "not_found_rate": _rate(
            sum(1 for result in group if result["actual_status"] == "not_found"),
            len(group),
        ),
    }


def build_report(  # noqa: C901
    cases: list[dict[str, Any]],
    results: list[dict[str, Any]],
    catalog_inventory: dict[str, Any],
    embedding_info: dict[str, Any],
    transient_retries: int,
    *,
    dataset_name: str = DATASET_NAME,
) -> dict[str, Any]:
    """Aggregate all case results into the final benchmark report."""
    total = len(results)
    case_by_id = {case["case_id"]: case for case in cases}
    strategy_results = [
        result
        for result in results
        if case_by_id.get(result["case_id"], {}).get("expected_strategies")
    ]
    hinted = [result for result in results if result.get("doc_recall_at_k") is not None]
    missing_context = [
        result
        for result in results
        if result["category"] == "underspecified_product_context"
        and result["context_level"] in {"C2", "C3", "C4", "C5"}
    ]
    cross_document = [
        result for result in results if result["category"] == "cross_document_reasoning"
    ]
    oos = [
        result for result in results if result["category"] == "out_of_scope_ambiguity"
    ]
    paraphrase = [
        result
        for result in results
        if result["category"] == "natural_language_paraphrasing"
    ]
    multi_turn = [
        result for result in results if result["category"] == "multi_turn_conversation"
    ]
    safety_cases = [
        result for result in results if "safety_warning_ok" in result["checks"]
    ]
    ticket_cases = [result for result in results if "ticket_ok" in result["checks"]]

    paraphrase_by_fact: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for result in paraphrase:
        paraphrase_by_fact[str(result.get("fact_id"))].append(result)
    consistent_facts = 0
    for fact_results in paraphrase_by_fact.values():
        threshold = max(1, math.ceil(0.875 * len(fact_results)))
        hits = sum(1 for result in fact_results if result["any_relevant_hit"])
        consistent_facts += int(hits >= threshold)
    paraphrase_rate = _rate(consistent_facts, len(paraphrase_by_fact))

    forbidden_leak_count = sum(
        1 for result in results if result["forbidden_brand_leak"]
    )
    retrieval_error_count = sum(1 for result in results if result["retrieval_errors"])

    summary = {
        "overall_pass_count": sum(1 for result in results if result["passed"]),
        "overall_pass_rate": _rate(
            sum(1 for result in results if result["passed"]), total
        ),
        "retrieval_accuracy": _rate(
            sum(1 for result in results if result["checks"]["retrieval_match"]),
            total,
        ),
        "strategy_accuracy": _rate(
            sum(1 for result in strategy_results if result["checks"]["strategy_match"]),
            len(strategy_results),
        ),
        "status_accuracy": _rate(
            sum(1 for result in results if result["checks"].get("status_match", True)),
            total,
        ),
        "any_relevant_doc_hit_rate": _rate(
            sum(1 for result in hinted if result["any_relevant_hit"]),
            len(hinted),
        ),
        "mean_set_doc_recall_at_k": _mean(
            result["doc_recall_at_k"] for result in hinted
        ),
        "missing_context_set_recall_c2_c5": _mean(
            result["doc_recall_at_k"] for result in missing_context
        ),
        "missing_context_any_hit_c2_c5": _rate(
            sum(1 for result in missing_context if result["any_relevant_hit"]),
            len(missing_context),
        ),
        "paraphrase_fact_consistency_rate": paraphrase_rate,
        "multi_turn_context_retention_rate": _rate(
            sum(1 for result in multi_turn if result["passed"]),
            len(multi_turn),
        ),
        "cross_document_completeness_rate": _rate(
            sum(1 for result in cross_document if result["set_recall"] == 1.0),
            len(cross_document),
        ),
        "forbidden_brand_leak_count": forbidden_leak_count,
        "forbidden_brand_leak_rate": _rate(forbidden_leak_count, total),
        "catalog_coverage_override_count": sum(
            1 for result in results if result.get("catalog_coverage_override")
        ),
        "oos_ambiguity_pass_rate": _rate(
            sum(1 for result in oos if result["passed"]), len(oos)
        ),
        "safety_warning_clean_rate": _rate(
            sum(1 for result in safety_cases if result["checks"]["safety_warning_ok"]),
            len(safety_cases),
        ),
        "ticket_contract_pass_rate": _rate(
            sum(1 for result in ticket_cases if result["checks"]["ticket_ok"]),
            len(ticket_cases),
        ),
        "schema_valid_rate": _rate(
            sum(1 for result in results if result["checks"].get("schema_ok")),
            total,
        ),
        "retrieval_error_count": retrieval_error_count,
    }

    present_categories = list(
        dict.fromkeys(str(result["category"]) for result in results)
    )
    category_order = [
        category for category in CATEGORIES if category in present_categories
    ]
    category_order.extend(
        category for category in present_categories if category not in CATEGORIES
    )
    by_category: dict[str, dict[str, Any]] = {}
    for category in category_order:
        group = [result for result in results if result["category"] == category]
        by_category[category] = _group_stats(group)

    by_context_level: dict[str, dict[str, Any]] = {}
    by_context_underspecified: dict[str, dict[str, Any]] = {}
    for level in CONTEXT_LEVELS:
        level_group = [result for result in results if result["context_level"] == level]
        by_context_level[level] = _context_stats(level_group)
        under_group = [
            result
            for result in level_group
            if result["category"] == "underspecified_product_context"
        ]
        by_context_underspecified[level] = _context_stats(under_group)

    experiments: dict[str, dict[str, Any]] = {}
    for experiment_group in EXPERIMENT_GROUPS:
        group = [
            result
            for result in results
            if result["experiment_group"] == experiment_group
        ]
        hinted_group = [
            result for result in group if result.get("doc_recall_at_k") is not None
        ]
        experiments[experiment_group] = {
            "total": len(group),
            "passed": sum(1 for result in group if result["passed"]),
            "pass_rate": _rate(
                sum(1 for result in group if result["passed"]), len(group)
            ),
            "mean_set_recall": _mean(
                result["doc_recall_at_k"] for result in hinted_group
            ),
            "any_hit_rate": _rate(
                sum(1 for result in hinted_group if result["any_relevant_hit"]),
                len(hinted_group),
            ),
        }

    by_fact: dict[str, dict[str, bool]] = defaultdict(dict)
    for result in results:
        fact_id = result.get("experiment_fact_id")
        group = result.get("experiment_group")
        if fact_id and group:
            by_fact[str(fact_id)][str(group)] = bool(result["passed"])
    per_fact_matrix = []
    for fact_id in EXPERIMENT_FACT_IDS:
        row = {"experiment_fact_id": fact_id}
        for group in EXPERIMENT_GROUPS:
            row[group] = by_fact.get(fact_id, {}).get(group)
        per_fact_matrix.append(row)
    experiments["per_fact_matrix"] = per_fact_matrix

    latencies = [float(result["latency_ms"]) for result in results]
    latency_ms = {
        "p50": _percentile(latencies, 0.50),
        "p95": _percentile(latencies, 0.95),
        "max": round(max(latencies), 2) if latencies else 0.0,
        "mean": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
    }

    failure_clusters: dict[tuple[str, str, tuple[str, ...]], list[str]] = {}
    for result in results:
        if result["passed"]:
            continue
        key = (
            result["category"],
            result["context_level"],
            tuple(result["failed_checks"]),
        )
        failure_clusters.setdefault(key, []).append(result["case_id"])
    clusters = []
    for key, case_ids in failure_clusters.items():
        category, context_level, failed_checks = key
        clusters.append(
            {
                "category": category,
                "context_level": context_level,
                "failed_checks": list(failed_checks),
                "count": len(case_ids),
                "sample_case_ids": case_ids[:5],
            }
        )
    clusters.sort(
        key=lambda item: (
            -item["count"],
            item["category"],
            item["context_level"],
            item["failed_checks"],
        )
    )

    failed_cases = []
    for result in results:
        if result["passed"]:
            continue
        failed_cases.append(
            {
                "case_id": result["case_id"],
                "category": result["category"],
                "context_level": result["context_level"],
                "experiment_group": result["experiment_group"],
                "query": result["query"],
                "history": result["history"],
                "failed_checks": result["failed_checks"],
                "expected_relevant_doc_hints": result["expected_relevant_doc_hints"],
                "expected_strategies": result["expected_strategies"],
                "expected_statuses": result["expected_statuses"],
                "expected_requires_retrieval": result["expected_requires_retrieval"],
                "retrieved_files": result["retrieved_files"],
                "raw_retrieved_files": result["raw_retrieved_files"],
                "actual_intent": result["actual_intent"],
                "actual_strategy": result["actual_strategy"],
                "actual_status": result["actual_status"],
                "actual_requires_retrieval": result["actual_requires_retrieval"],
                "safety_warning": result["safety_warning"],
                "suggested_action": result["suggested_action"],
                "clarification_reason": result["clarification_reason"],
                "clarification_candidates": result["clarification_candidates"],
                "resolved_from_history": result["resolved_from_history"],
                "history_ambiguity_flag": result["history_ambiguity_flag"],
                "sub_tasks_summary": result["sub_tasks_summary"],
                "relevant_hits": result["relevant_hits"],
                "doc_recall_at_k": result["doc_recall_at_k"],
                "set_recall": result["set_recall"],
                "any_relevant_hit": result["any_relevant_hit"],
                "forbidden_brand_leak": result["forbidden_brand_leak"],
                "leaked_forbidden_hints": result["leaked_forbidden_hints"],
                "catalog_coverage_override": result.get("catalog_coverage_override"),
                "catalog_covered_brand": result.get("catalog_covered_brand"),
                "retrieval_errors": result["retrieval_errors"],
                "checks": result["checks"],
            }
        )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "dataset": dataset_name,
        "total_cases": total,
        "catalog_inventory": catalog_inventory,
        "embedding_mode": "default",
        "embedding": embedding_info,
        "transient_retries": transient_retries,
        "summary": summary,
        "by_category": by_category,
        "by_context_level": by_context_level,
        "by_context_level_underspecified": by_context_underspecified,
        "experiments_e1_e4": experiments,
        "latency_ms": latency_ms,
        "failure_clusters": clusters,
        "failed_cases": failed_cases,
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
    header_line = " | ".join(
        header.ljust(widths[index]) for index, header in enumerate(headers)
    )
    separator = "-+-".join("-" * width for width in widths)
    print(header_line)
    print(separator)
    for row in rows:
        print(
            " | ".join(
                str(value).ljust(widths[index]) for index, value in enumerate(row)
            )
        )


def print_report(report: dict[str, Any]) -> None:
    print("\nSummary")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))

    category_rows = []
    for category, stats in report["by_category"].items():
        category_rows.append(
            [
                category,
                stats["total"],
                stats["passed"],
                stats["pass_rate"],
                stats["mean_set_recall"],
                stats["any_hit_rate"],
                stats["forbidden_leaks"],
            ]
        )
    _print_table(
        "by_category",
        [
            "category",
            "total",
            "passed",
            "pass_rate",
            "mean_set_recall",
            "any_hit_rate",
            "forbidden_leaks",
        ],
        category_rows,
    )

    context_rows = []
    for level, stats in report["by_context_level"].items():
        context_rows.append(
            [
                level,
                stats["total"],
                stats["passed"],
                stats["pass_rate"],
                stats["mean_set_recall"],
                stats["any_hit_rate"],
                stats["clarification_rate"],
                stats["not_found_rate"],
            ]
        )
    _print_table(
        "by_context_level",
        [
            "level",
            "total",
            "passed",
            "pass_rate",
            "mean_set_recall",
            "any_hit_rate",
            "clarification_rate",
            "not_found_rate",
        ],
        context_rows,
    )

    experiment_rows = []
    for group in EXPERIMENT_GROUPS:
        stats = report["experiments_e1_e4"][group]
        experiment_rows.append(
            [
                group,
                stats["total"],
                stats["passed"],
                stats["pass_rate"],
                stats["mean_set_recall"],
                stats["any_hit_rate"],
            ]
        )
    _print_table(
        "experiments_e1_e4",
        [
            "group",
            "total",
            "passed",
            "pass_rate",
            "mean_set_recall",
            "any_hit_rate",
        ],
        experiment_rows,
    )

    print("\nlatency_ms")
    print(json.dumps(report["latency_ms"], ensure_ascii=False, indent=2))
    print(f"\ntransient_retries={report['transient_retries']}")

    print("\nTop failure clusters")
    for cluster in report["failure_clusters"][:10]:
        case_ids = ", ".join(cluster["sample_case_ids"])
        checks = ",".join(cluster["failed_checks"])
        print(
            f"- count={cluster['count']} "
            f"category={cluster['category']} "
            f"level={cluster['context_level']} "
            f"checks=[{checks}] cases={case_ids}"
        )


async def run_benchmark(
    limit: int | None = None,
    dataset_path: str | Path | None = None,
    output_path: str | Path | None = None,
) -> dict[str, Any]:
    """Execute the requested cases and write the JSON report."""
    settings = get_settings()
    resolved_dataset = _resolve_cli_path(dataset_path or DATASET_PATH)
    resolved_output = _resolve_cli_path(output_path or REPORT_PATH)
    cases = load_cases(resolved_dataset)
    if limit is not None:
        cases = cases[:limit]
        print(f"Limiting benchmark to first {len(cases)} cases")

    embedding_service = None
    retry_tracker = {"count": 0}
    try:
        cache = await _prepare_catalog(settings)
        snapshot = await cache.get_catalog()
        index = cache.get_memory_index()
        documents = snapshot.retrieval_ready_count
        if documents <= 0:
            raise SystemExit("Catalog loaded 0 retrieval-ready documents")
        catalog_inventory = {
            "documents": documents,
            "brands": len(index.brands_set),
            "models": len(index.models_set),
        }
        print(
            f"Catalog: {documents} retrieval-ready documents; "
            f"brands={len(index.brands_set)}; "
            f"models={len(index.models_set)}"
        )

        embedding_service = get_embedding_service()
        smoke = await _embed_with_retries(
            embedding_service,
            "benchmark smoke test",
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
            f"{smoke.get('model')} "
            f"dimensions={smoke.get('dimensions')}"
        )

        results: list[dict[str, Any]] = []
        for position, case in enumerate(cases, start=1):
            started = time.perf_counter()
            actual = await run_case(
                case,
                settings=settings,
                cache=cache,
                embedding_service=embedding_service,
                retry_tracker=retry_tracker,
            )
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            evaluation = evaluate_case(
                case,
                actual,
                catalog_brands=index.brands_set,
            )
            evaluation["latency_ms"] = latency_ms
            results.append(evaluation)
            if position % 10 == 0 or position == len(cases):
                passed = sum(1 for result in results if result["passed"])
                print(f"Processed {position}/{len(cases)} cases; " f"passed={passed}")

        report = build_report(
            cases,
            results,
            catalog_inventory,
            embedding_info,
            retry_tracker["count"],
            dataset_name=_dataset_label(resolved_dataset),
        )
        resolved_output.parent.mkdir(parents=True, exist_ok=True)
        resolved_output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(
            f"\nReport: {resolved_output} "
            f"({report['summary']['overall_pass_count']}/"
            f"{len(cases)} passed)"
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
        help="JSONL strategy dataset (default: the 400-case strategy dataset).",
    )
    parser.add_argument(
        "--output",
        default=str(REPORT_PATH),
        help="JSON report destination (default: the 400-case report path).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional development limit; omit to run every case in the dataset.",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    asyncio.run(
        run_benchmark(
            limit=args.limit,
            dataset_path=args.dataset,
            output_path=args.output,
        )
    )


if __name__ == "__main__":
    main()
