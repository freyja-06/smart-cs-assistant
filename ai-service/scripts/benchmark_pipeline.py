"""Phase 4 deterministic pipeline benchmark and RRF grid-search regression lock."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
from pathlib import Path
from typing import Any

SERVICE_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = SERVICE_DIR.parent
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

from app.config import get_settings  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.dependencies import get_embedding_service  # noqa: E402
from app.services.catalog.source_selector import select_catalog_sources  # noqa: E402
from app.services.entity_resolution.entity_resolver import (  # noqa: E402
    resolve_entities,
)
from app.services.evidence.evidence_builder import build_evidence_items  # noqa: E402
from app.services.evidence.evidence_validator import (  # noqa: E402
    validate_evidence_bundle,
)
from app.services.orchestration.decision_engine import decide_strategy  # noqa: E402
from app.services.orchestration.query_pipeline import (  # noqa: E402
    DeterministicAgentService,
)
from app.services.orchestration.state import (  # noqa: E402
    QueryState,
    QueryStrategy,
    RetrievalRequest,
)
from app.services.orchestration.templates import render_template_response  # noqa: E402
from app.services.query_engine.conversation_resolver import (  # noqa: E402
    resolve_conversation_context,
)
from app.services.query_engine.entity_extractor import extract_entities  # noqa: E402
from app.services.query_engine.input_processor import process_input  # noqa: E402
from app.services.query_engine.intent_classifier import classify_intent  # noqa: E402
from app.services.query_engine.query_decomposer import decompose_query  # noqa: E402
from app.services.retrieval.retriever import execute_retrieval_requests  # noqa: E402
from langchain_core.language_models.fake_chat_models import (  # noqa: E402
    GenericFakeChatModel,
)

try:  # pragma: no cover - script execution
    from manual_probe_l1_l7 import _prepare_catalog
except ImportError:  # pragma: no cover
    from scripts.manual_probe_l1_l7 import _prepare_catalog

DATASET_PATH = SERVICE_DIR / "tests/eval/golden_dataset.jsonl"
REPORT_PATH = ROOT_DIR / "docs/benchmarks/phase4_pipeline_report.json"
BASELINE_PATH = ROOT_DIR / "docs/benchmarks/phase4_pipeline_baseline.json"
GRID_WEIGHTS = (0.6, 0.8, 1.0, 1.2)
GRID_KS = (30, 45, 60)


def _resolve_path(value: str | Path) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else (Path.cwd() / path).resolve()


def load_cases(path: str | Path) -> list[dict[str, Any]]:
    dataset = _resolve_path(path)
    cases = [
        json.loads(line)
        for line in dataset.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not cases:
        raise SystemExit(f"No cases found in {dataset}")
    ids = [case.get("case_id") for case in cases]
    if any(not case_id for case_id in ids) or len(ids) != len(set(ids)):
        raise SystemExit("Every case must have a unique non-empty case_id")
    return cases


def _apply(state: QueryState, updates: dict[str, Any]) -> QueryState:
    return state.model_copy(update=updates)


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for value in values:
        key = str(value or "").strip()
        if key and key.casefold() not in seen:
            seen.add(key.casefold())
            output.append(key)
    return output


def _doc_ids(rows_by_query: dict[str, list[dict[str, Any]]], order: list[str]):
    doc_ids: list[str] = []
    for sub_query_id in order:
        for row in rows_by_query.get(sub_query_id, []):
            document_id = str(row.get("document_id") or "").strip()
            if document_id:
                doc_ids.append(document_id)
    return _unique(doc_ids)


def _resolved_values(state: QueryState, entity_type: str) -> list[str]:
    return sorted(
        {
            item.canonical_value.casefold()
            for item in state.resolved_entities
            if item.entity_type == entity_type
            and item.is_confirmed
            and item.canonical_value
        }
    )


def _expected_values(values: list[str]) -> list[str]:
    return sorted({value.casefold() for value in values if value})


def _query_brands(case: dict[str, Any]) -> set[str]:
    brands = [str(value).casefold() for value in case.get("expected_brands") or []]
    return {brand for brand in brands if brand}


def _brand_contamination(
    case: dict[str, Any],
    doc_ids: list[str],
    index: Any,
) -> bool:
    brands = _query_brands(case)
    if not brands:
        return False
    for document_id in doc_ids:
        entry = index.entries_by_id.get(document_id)
        if entry is None:
            continue
        entry_brand = (entry.brand or "").casefold()
        if entry_brand and entry_brand not in brands:
            return True
    return False


async def run_case(
    case: dict[str, Any],
    *,
    settings: Any,
    cache: Any,
    embedding_service: Any,
) -> dict[str, Any]:
    tuning = settings.pipeline_tuning
    state = QueryState(
        trace_id=f"benchmark-{case['case_id']}",
        raw_query=case["query"],
        history=list(case.get("history") or []),
        explicit_product_model=case.get("product_model"),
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
    if state.history:
        resolution = resolve_conversation_context(
            state,
            history_window=tuning.conversation_history_window,
            catalog_index=cache.get_memory_index(),
        )
        values: dict[str, Any] = {
            "extracted_brands": resolution.extracted_brands,
            "extracted_models": resolution.extracted_models,
            "resolved_from_history": resolution.resolved_from_history,
            "history_ambiguity_flag": resolution.history_ambiguity_flag,
            "requires_clarification": resolution.requires_clarification,
            "clarification_reason": resolution.clarification_reason,
            "clarification_candidates": resolution.clarification_candidates,
        }
        if resolution.intent is not None:
            values["intent"] = resolution.intent
        if resolution.extracted_error_codes:
            values["extracted_error_codes"] = resolution.extracted_error_codes
        state = _apply(state, values)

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

    actual = {
        "case_id": case["case_id"],
        "group": case.get("group"),
        "intent": state.intent.value,
        "strategy": state.strategy.value,
        "expected_intent": case.get("expected_intent"),
        "expected_strategy": case.get("expected_strategy"),
        "models": _resolved_values(state, "product_model"),
        "expected_models": _expected_values(case.get("expected_models") or []),
        "error_codes": _resolved_values(state, "error_code"),
        "expected_error_codes": _expected_values(
            case.get("expected_error_codes") or []
        ),
        "status": "not_found",
        "doc_ids": [],
        "retrieval_errors": 0,
        "brand_contamination": False,
    }
    if not state.requires_retrieval:
        return actual

    tasks = decompose_query(
        state,
        max_sub_queries=tuning.max_sub_queries,
        catalog_index=cache.get_memory_index(),
    )
    selected_tasks = []
    requests = []
    for task in tasks:
        selection = select_catalog_sources(
            task, cache, tenant_scope=state.tenant_scope, tuning=tuning
        )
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
                vector_weight=tuning.rrf_vector_weight,
                fts_weight=tuning.rrf_fts_weight,
            )
        )
    state = _apply(state, {"sub_tasks": selected_tasks})
    outcome = await execute_retrieval_requests(
        requests,
        embedding_service=embedding_service,
        tuning=tuning,
        session_factory=AsyncSessionLocal,
    )
    doc_ids = _doc_ids(outcome.results, [task.sub_query_id for task in selected_tasks])
    items, warning = build_evidence_items(selected_tasks, outcome.results, tuning)
    bundle, _ = validate_evidence_bundle(state, items, warning, tuning)
    actual.update(
        {
            "status": bundle.overall_status.value,
            "doc_ids": doc_ids,
            "retrieval_errors": len(outcome.errors),
            "brand_contamination": _brand_contamination(
                case, doc_ids, cache.get_memory_index()
            ),
        }
    )
    return actual


def _dcg(relevances: list[int]) -> float:
    return sum(
        (2**relevance - 1) / math.log2(index + 2)
        for index, relevance in enumerate(relevances)
    )


def _retrieval_metrics(
    expected: list[str], retrieved: list[str]
) -> tuple[float, float, float] | None:
    relevant = {str(value) for value in expected if value}
    if not relevant:
        return None
    top = retrieved[:5]
    hits = [value for value in top if value in relevant]
    recall = len(hits) / len(relevant)
    first_rank = next(
        (index + 1 for index, value in enumerate(top) if value in relevant), None
    )
    mrr = 0.0 if first_rank is None else 1.0 / first_rank
    gains = [1 if value in relevant else 0 for value in top]
    ideal = [1] * min(len(relevant), 5)
    ndcg = _dcg(gains) / _dcg(ideal) if ideal else 0.0
    return round(recall, 4), round(mrr, 4), round(ndcg, 4)


def compute_metrics(cases: list[dict[str, Any]], results: list[dict[str, Any]]):
    intent_correct = 0
    intent_total = 0
    model_correct = 0
    model_total = 0
    error_correct = 0
    error_total = 0
    recall_values: list[float] = []
    mrr_values: list[float] = []
    ndcg_values: list[float] = []
    fake_error_total = 0
    false_sufficient = 0
    brand_total = 0
    brand_leaks = 0
    retrieval_errors = 0

    for case, actual in zip(cases, results, strict=True):
        if case.get("expected_intent"):
            intent_total += 1
            intent_correct += actual["intent"] == case["expected_intent"]
        model_total += 1
        model_correct += actual["models"] == actual["expected_models"]
        error_total += 1
        error_correct += actual["error_codes"] == actual["expected_error_codes"]

        values = _retrieval_metrics(
            case.get("expected_relevant_doc_ids") or [], actual["doc_ids"]
        )
        if values is not None:
            recall_values.append(values[0])
            mrr_values.append(values[1])
            ndcg_values.append(values[2])

        if case.get("is_fake_error_code"):
            fake_error_total += 1
            false_sufficient += actual["status"] == "sufficient"
        if _query_brands(case) and actual["doc_ids"]:
            brand_total += 1
            brand_leaks += bool(actual["brand_contamination"])
        retrieval_errors += actual["retrieval_errors"] > 0

    return {
        "intent_accuracy": (
            round(intent_correct / intent_total, 4) if intent_total else None
        ),
        "model_accuracy": (
            round(model_correct / model_total, 4) if model_total else None
        ),
        "error_accuracy": (
            round(error_correct / error_total, 4) if error_total else None
        ),
        "recall_at_5": (
            round(sum(recall_values) / len(recall_values), 4) if recall_values else None
        ),
        "mrr_at_5": round(sum(mrr_values) / len(mrr_values), 4) if mrr_values else None,
        "ndcg_at_5": (
            round(sum(ndcg_values) / len(ndcg_values), 4) if ndcg_values else None
        ),
        "false_sufficient_rate": (
            round(false_sufficient / fake_error_total, 4) if fake_error_total else 0.0
        ),
        "brand_cross_contamination_rate": (
            round(brand_leaks / brand_total, 4) if brand_total else 0.0
        ),
        "retrieval_error_rate": round(retrieval_errors / len(results), 4),
        "cases": len(results),
        "retrieval_cases": len(recall_values),
        "fake_error_cases": fake_error_total,
    }


class _CachedEmbedding:
    def __init__(self, base: Any) -> None:
        self.base = base
        self.cache: dict[str, Any] = {}

    async def embed(self, text: str, **kwargs: Any):
        key = text.casefold()
        if key not in self.cache:
            self.cache[key] = await self.base.embed(text, **kwargs)
        return self.cache[key]


async def _measure_first_token(service: DeterministicAgentService, query: str):
    started = time.perf_counter()
    async for item in service.stream(message=query):
        if isinstance(item, str) and item:
            return round((time.perf_counter() - started) * 1000, 2)
    return None


async def measure_ttft(
    settings: Any,
    cache: Any,
    embedding_service: Any,
    cases: list[dict[str, Any]],
) -> dict[str, float | None]:
    service = DeterministicAgentService(
        settings,
        catalog_cache=cache,
        embedding_service=embedding_service,
        session_factory=AsyncSessionLocal,
        llm_factory=lambda *args, **kwargs: GenericFakeChatModel(
            messages=iter(["Theo tài liệu, mình đã kiểm tra."])
        ),
    )
    template_ms = await _measure_first_token(service, "Xin chào")
    happy_case = next(
        (
            case
            for case in cases
            if case.get("expected_requires_retrieval")
            and case.get("expected_relevant_doc_ids")
        ),
        None,
    )
    happy_ms = (
        await _measure_first_token(service, happy_case["query"]) if happy_case else None
    )
    template_state = QueryState(
        trace_id="ttft-template",
        raw_query="Xin chào",
        normalized_query="Xin chào",
        strategy=QueryStrategy.DIRECT_RESPONSE,
    )
    started = time.perf_counter()
    for _ in range(100):
        render_template_response(template_state)
    internal_template_ms = round((time.perf_counter() - started) * 10, 4)
    return {
        "ttft_template_ms": template_ms,
        "ttft_happy_path_ms": happy_ms,
        "internal_template_render_ms": internal_template_ms,
    }


async def run_config(
    cases: list[dict[str, Any]],
    *,
    settings: Any,
    cache: Any,
    embedding_service: Any,
) -> list[dict[str, Any]]:
    return [
        await run_case(
            case,
            settings=settings,
            cache=cache,
            embedding_service=embedding_service,
        )
        for case in cases
    ]


def _tuning_variant(settings: Any, *, fts_weight: float, rrf_k: int):
    tuning = settings.pipeline_tuning.model_copy(
        update={"rrf_fts_weight": fts_weight, "rrf_k": rrf_k}
    )
    return settings.model_copy(update={"pipeline_tuning": tuning})


def _score(metrics: dict[str, Any]) -> tuple:
    return (
        metrics.get("recall_at_5") or 0.0,
        metrics.get("ndcg_at_5") or 0.0,
        metrics.get("mrr_at_5") or 0.0,
        metrics.get("intent_accuracy") or 0.0,
        -(metrics.get("false_sufficient_rate") or 0.0),
        -(metrics.get("brand_cross_contamination_rate") or 0.0),
    )


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default=str(DATASET_PATH))
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--output", default=str(REPORT_PATH))
    parser.add_argument("--baseline", default=str(BASELINE_PATH))
    parser.add_argument("--write-baseline", action="store_true")
    parser.add_argument("--grid-search", action="store_true")
    parser.add_argument("--skip-ttft", action="store_true")
    args = parser.parse_args()

    cases = load_cases(args.dataset)
    if args.limit:
        cases = cases[: args.limit]
    settings = get_settings()
    cache = await _prepare_catalog(settings)
    embedding_service = _CachedEmbedding(get_embedding_service())
    started = time.perf_counter()

    results = await run_config(
        cases,
        settings=settings,
        cache=cache,
        embedding_service=embedding_service,
    )
    metrics = compute_metrics(cases, results)
    ttft = (
        {"skipped": True}
        if args.skip_ttft
        else await measure_ttft(settings, cache, embedding_service, cases)
    )

    report: dict[str, Any] = {
        "dataset": str(_resolve_path(args.dataset)),
        "cases": len(cases),
        "duration_seconds": round(time.perf_counter() - started, 2),
        "metrics": metrics,
        "ttft": ttft,
        "kpi": {
            "ttft_template_under_100ms": (
                ttft.get("ttft_template_ms") is not None
                and ttft["ttft_template_ms"] < 100
            ),
            "ttft_happy_path_under_2500ms": (
                ttft.get("ttft_happy_path_ms") is not None
                and ttft["ttft_happy_path_ms"] < 2500
            ),
            "internal_template_under_50ms": (
                ttft.get("internal_template_render_ms") is not None
                and ttft["internal_template_render_ms"] < 50
            ),
            "zero_brand_cross_contamination": (
                metrics["brand_cross_contamination_rate"] == 0.0
            ),
            "zero_false_sufficient_on_fake_error_codes": (
                metrics["false_sufficient_rate"] == 0.0
            ),
        },
    }

    baseline_path = _resolve_path(args.baseline)
    if baseline_path.exists() and not args.write_baseline:
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        keys = (
            "intent_accuracy",
            "model_accuracy",
            "error_accuracy",
            "recall_at_5",
            "mrr_at_5",
            "ndcg_at_5",
        )
        regressions = {}
        for key in keys:
            before = (baseline.get("metrics") or {}).get(key)
            after = metrics.get(key)
            if before is not None and after is not None and after < before - 0.02:
                regressions[key] = {"baseline": before, "current": after}
        report["regression_lock"] = {
            "baseline": str(baseline_path),
            "passed": not regressions,
            "regressions": regressions,
        }
    elif args.write_baseline:
        baseline_path.parent.mkdir(parents=True, exist_ok=True)
        baseline_path.write_text(
            json.dumps({"metrics": metrics, "ttft": ttft}, ensure_ascii=False, indent=2)
            + "\n",
            encoding="utf-8",
        )
        report["regression_lock"] = {
            "baseline": str(baseline_path),
            "written": True,
        }

    if args.grid_search:
        grid_results = []
        for weight in GRID_WEIGHTS:
            for rrf_k in GRID_KS:
                variant = _tuning_variant(settings, fts_weight=weight, rrf_k=rrf_k)
                variant_results = await run_config(
                    cases,
                    settings=variant,
                    cache=cache,
                    embedding_service=embedding_service,
                )
                grid_metrics = compute_metrics(cases, variant_results)
                grid_results.append(
                    {
                        "rrf_fts_weight": weight,
                        "rrf_k": rrf_k,
                        "metrics": grid_metrics,
                    }
                )
        best = max(grid_results, key=lambda item: _score(item["metrics"]))
        base_tuning = settings.pipeline_tuning
        if _score(best["metrics"]) == _score(metrics):
            best = next(
                (
                    item
                    for item in grid_results
                    if item["rrf_fts_weight"] == base_tuning.rrf_fts_weight
                    and item["rrf_k"] == base_tuning.rrf_k
                ),
                best,
            )
        report["grid_search"] = {
            "grid": {
                "rrf_fts_weight": list(GRID_WEIGHTS),
                "rrf_k": list(GRID_KS),
            },
            "results": grid_results,
            "best": best,
            "selection": (
                "retained_base_on_tie"
                if _score(best["metrics"]) == _score(metrics)
                else "improved"
            ),
            "regression_against_base": {
                "passed": _score(best["metrics"]) >= _score(metrics),
                "base_score": list(_score(metrics)),
                "best_score": list(_score(best["metrics"])),
            },
        }

    output = _resolve_path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
