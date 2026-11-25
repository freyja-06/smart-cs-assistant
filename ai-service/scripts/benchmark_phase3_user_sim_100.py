"""Benchmark 100 user-simulation cases through the real L1->L7 pipeline."""

from __future__ import annotations

import json
import math
import sys
import time
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SERVICE_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = SERVICE_DIR.parent
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

DATASET_PATH = SERVICE_DIR / "tests/eval/phase3_user_sim_100.jsonl"
REPORT_PATH = ROOT_DIR / "docs/benchmarks/phase3_user_sim_100_report.json"
DATASET_NAME = "tests/eval/phase3_user_sim_100.jsonl"

from app.config import get_settings  # noqa: E402
from app.core.database import engine  # noqa: E402
from app.core.dependencies import get_embedding_service  # noqa: E402

try:
    from .manual_probe_l1_l7 import _prepare_catalog, probe_query  # noqa: E402
except ImportError:  # pragma: no cover - direct script execution
    from manual_probe_l1_l7 import _prepare_catalog, probe_query  # noqa: E402

OUT_OF_CATALOG_CASE_IDS = {"USIM-099", "USIM-100"}
MULTI_SOURCE_CATEGORIES = {
    "multi_source_comparison",
    "multi_source_cross_doc_type",
    "error_code_multi",
}
CATEGORIES = (
    "manual_usage_clean",
    "error_code_real",
    "manual_usage_noisy_casual",
    "error_code_fake_or_cross_brand",
    "troubleshooting_and_spec",
    "warranty_single_and_exclusions",
    "multi_source_comparison",
    "greeting_ood_and_safety",
    "multi_source_cross_doc_type",
    "action_request",
    "clarification_ambiguous",
    "error_code_multi",
)
CHECK_ORDER = (
    "retrieval_match",
    "strategy_match",
    "intent_match",
    "status_match",
    "citation_hit",
    "forbidden_leak",
    "safety_warning_ok",
    "ticket_ok",
    "schema_ok",
    "retrieval_errors",
)


def load_cases() -> list[dict[str, Any]]:
    """Read the full JSONL dataset without altering it."""
    with DATASET_PATH.open("r", encoding="utf-8") as handle:
        cases = [json.loads(line) for line in handle if line.strip()]

    expected_ids = [f"USIM-{index:03d}" for index in range(1, 101)]
    if len(cases) != 100 or [case.get("case_id") for case in cases] != expected_ids:
        raise SystemExit(
            f"Expected 100 ordered cases in {DATASET_PATH}, got {len(cases)}"
        )
    return cases


def _casefold_hints(hints: Iterable[Any]) -> list[str]:
    return [str(hint).casefold() for hint in hints if str(hint)]


def _citation_file_names(citations: Iterable[dict[str, Any]]) -> list[str]:
    return [str(citation.get("file_name") or "").casefold() for citation in citations]


def _has_any_citation_hint(
    citations: Iterable[dict[str, Any]], hints: Iterable[Any]
) -> bool:
    file_names = _citation_file_names(citations)
    return any(
        hint in file_name for hint in _casefold_hints(hints) for file_name in file_names
    )


def _has_all_citation_hints(
    citations: Iterable[dict[str, Any]], hints: Iterable[Any]
) -> bool:
    file_names = _citation_file_names(citations)
    return all(
        any(hint in file_name for file_name in file_names)
        for hint in _casefold_hints(hints)
    )


def evaluate_case(expected: dict[str, Any], actual: dict[str, Any]) -> dict[str, Any]:
    """Score one pipeline result against its deterministic expectations."""
    checks: dict[str, bool] = {}
    citations = actual.get("citations") or []
    forbidden_hints = expected.get("forbidden_brand_file_hints") or []
    citation_hints = expected.get("expected_citation_file_hints") or []

    if expected.get("case_id") in OUT_OF_CATALOG_CASE_IDS:
        checks["retrieval_match"] = (
            actual.get("overall_status") == "not_found"
            and not citations
            and not _has_any_citation_hint(citations, forbidden_hints)
        )
    else:
        checks["retrieval_match"] = actual.get("requires_retrieval") == expected.get(
            "expected_requires_retrieval"
        )

    strategies = expected.get("expected_strategies") or []
    if strategies:
        checks["strategy_match"] = actual.get("strategy") in strategies

    intents = expected.get("expected_intents") or []
    if intents:
        checks["intent_match"] = actual.get("intent") in intents

    statuses = expected.get("expected_overall_statuses") or []
    checks["status_match"] = actual.get("overall_status") in statuses

    if citation_hints:
        checks["citation_hit"] = _has_all_citation_hints(citations, citation_hints)

    checks["forbidden_leak"] = not _has_any_citation_hint(citations, forbidden_hints)

    if expected.get("expect_safety_warning_null") is True:
        checks["safety_warning_ok"] = actual.get("safety_warning") is None

    ticket_expectation = expected.get("expect_ticket_draft")
    if ticket_expectation is True:
        action = actual.get("suggested_action")
        checks["ticket_ok"] = isinstance(action, dict) and "proposal_id" not in action
    elif ticket_expectation is False:
        checks["ticket_ok"] = actual.get("suggested_action") is None

    schema_valid = actual.get("schema_valid") or {}
    checks["schema_ok"] = all(bool(value) for value in schema_valid.values())
    checks["retrieval_errors"] = not actual.get("retrieval_errors")

    failed_checks = [
        check for check in CHECK_ORDER if check in checks and not checks[check]
    ]
    return {
        "passed": not failed_checks,
        "failed_checks": failed_checks,
        "checks": checks,
    }


def _rate(passed: int, total: int) -> float:
    return round(passed / total, 4) if total else 0.0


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


def _citation_summary(actual: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "file_name": citation.get("file_name"),
            "page_number": citation.get("page_number"),
        }
        for citation in actual.get("citations") or []
    ]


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


def build_actual_summary(actual: dict[str, Any]) -> dict[str, Any]:
    return {
        "intent": actual.get("intent"),
        "strategy": actual.get("strategy"),
        "requires_retrieval": actual.get("requires_retrieval"),
        "sub_tasks_summary": _sub_tasks_summary(actual),
        "overall_status": actual.get("overall_status"),
        "sufficiency": actual.get("sufficiency"),
        "validated_chunk_count": actual.get("validated_chunk_count"),
        "citations": _citation_summary(actual),
        "safety_warning": actual.get("safety_warning"),
        "suggested_action": actual.get("suggested_action"),
        "retrieval_errors": actual.get("retrieval_errors") or {},
        "schema_valid": actual.get("schema_valid") or {},
    }


def build_report(
    cases: list[dict[str, Any]],
    results: list[dict[str, Any]],
    catalog_inventory: dict[str, Any],
) -> dict[str, Any]:
    """Aggregate all case results into the final benchmark report."""
    case_by_id = {case["case_id"]: case for case in cases}
    pairs = [
        (case_by_id[result["case_id"]], result)
        for result in results
        if result["case_id"] in case_by_id
    ]
    total = len(results)

    def passed_check(check: str, subset: list[tuple[dict[str, Any], dict[str, Any]]]):
        return sum(1 for _, result in subset if check not in result["failed_checks"])

    strategy_pairs = [pair for pair in pairs if pair[0].get("expected_strategies")]
    intent_pairs = [pair for pair in pairs if pair[0].get("expected_intents")]
    citation_pairs = [
        pair for pair in pairs if pair[0].get("expected_citation_file_hints")
    ]
    safety_pairs = [
        pair for pair in pairs if pair[0].get("expect_safety_warning_null") is True
    ]
    ticket_pairs = [
        pair for pair in pairs if pair[0].get("expect_ticket_draft") is not None
    ]
    anti_hallucination_pairs = [
        result
        for _, result in pairs
        if result["category"] == "error_code_fake_or_cross_brand"
    ]
    multi_source_pairs = [
        result for _, result in pairs if result["category"] in MULTI_SOURCE_CATEGORIES
    ]

    forbidden_leak_count = sum(
        1 for result in results if "forbidden_leak" in result["failed_checks"]
    )
    retrieval_error_count = sum(
        1
        for result in results
        if (result["actual_summary"].get("retrieval_errors") or {})
    )

    summary = {
        "overall_pass_count": sum(1 for result in results if result["passed"]),
        "overall_pass_rate": _rate(
            sum(1 for result in results if result["passed"]), total
        ),
        "retrieval_accuracy": _rate(passed_check("retrieval_match", pairs), total),
        "strategy_accuracy": _rate(
            passed_check("strategy_match", strategy_pairs), len(strategy_pairs)
        ),
        "intent_accuracy": _rate(
            passed_check("intent_match", intent_pairs), len(intent_pairs)
        ),
        "status_accuracy": _rate(passed_check("status_match", pairs), total),
        "citation_hit_rate": _rate(
            passed_check("citation_hit", citation_pairs), len(citation_pairs)
        ),
        "forbidden_brand_leak_count": forbidden_leak_count,
        "forbidden_brand_leak_rate": _rate(forbidden_leak_count, total),
        "anti_hallucination_block_rate": _rate(
            sum(1 for result in anti_hallucination_pairs if result["passed"]),
            len(anti_hallucination_pairs),
        ),
        "multi_source_completeness_rate": _rate(
            sum(1 for result in multi_source_pairs if result["passed"]),
            len(multi_source_pairs),
        ),
        "safety_warning_clean_rate": _rate(
            passed_check("safety_warning_ok", safety_pairs), len(safety_pairs)
        ),
        "ticket_contract_pass_rate": _rate(
            passed_check("ticket_ok", ticket_pairs), len(ticket_pairs)
        ),
        "schema_valid_rate": _rate(passed_check("schema_ok", pairs), total),
        "retrieval_error_count": retrieval_error_count,
    }

    by_category: dict[str, dict[str, Any]] = {
        category: {
            "total": 0,
            "passed": 0,
            "pass_rate": 0.0,
            "forbidden_leaks": 0,
        }
        for category in CATEGORIES
    }
    for result in results:
        category = result["category"]
        stats = by_category.setdefault(
            category,
            {"total": 0, "passed": 0, "pass_rate": 0.0, "forbidden_leaks": 0},
        )
        stats["total"] += 1
        stats["passed"] += int(result["passed"])
        stats["forbidden_leaks"] += int("forbidden_leak" in result["failed_checks"])
    for stats in by_category.values():
        stats["pass_rate"] = _rate(stats["passed"], stats["total"])

    latencies = [float(result["latency_ms"]) for result in results]
    latency_ms = {
        "p50": _percentile(latencies, 0.50),
        "p95": _percentile(latencies, 0.95),
        "max": round(max(latencies), 2) if latencies else 0.0,
        "mean": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
    }

    failed_cases = [
        {
            "case_id": result["case_id"],
            "category": result["category"],
            "query": result["query"],
            "failed_checks": result["failed_checks"],
            "expected": case_by_id.get(result["case_id"], {}),
            "actual_summary": result["actual_summary"],
        }
        for result in results
        if not result["passed"]
    ]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "dataset": DATASET_NAME,
        "total_cases": total,
        "catalog_inventory": catalog_inventory,
        "embedding_mode": "default",
        "summary": summary,
        "latency_ms": latency_ms,
        "by_category": by_category,
        "failed_cases": failed_cases,
        "results": results,
    }


async def run_benchmark() -> dict[str, Any]:
    """Execute all cases and write the JSON report."""
    settings = get_settings()
    cases = load_cases()
    embedding_service = None

    try:
        if settings.embedding_provider != "shopaikey":
            raise SystemExit(
                "EMBEDDING_PROVIDER must be 'shopaikey' "
                f"(got {settings.embedding_provider!r}); local fallback is forbidden"
            )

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
            f"brands={len(index.brands_set)}; models={len(index.models_set)}"
        )

        embedding_service = get_embedding_service()
        try:
            smoke = await embedding_service.embed("benchmark smoke test")
        except Exception as exc:
            raise SystemExit(f"Embedding smoke test failed: {exc}") from exc
        vectors = smoke.get("embedding") or []
        if not vectors or not vectors[0]:
            raise SystemExit("Embedding smoke test returned no vectors")
        print(
            f"Embedding: {settings.embedding_provider}/{smoke.get('model')} "
            f"dimensions={smoke.get('dimensions')}"
        )

        results: list[dict[str, Any]] = []
        for position, case in enumerate(cases, start=1):
            started = time.perf_counter()
            actual = await probe_query(
                case["query"],
                settings=settings,
                cache=cache,
                embedding_service=embedding_service,
            )
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            evaluation = evaluate_case(case, actual)
            results.append(
                {
                    "case_id": case["case_id"],
                    "category": case["category"],
                    "query": case["query"],
                    "passed": evaluation["passed"],
                    "failed_checks": evaluation["failed_checks"],
                    "latency_ms": latency_ms,
                    "actual_summary": build_actual_summary(actual),
                }
            )
            if position % 10 == 0 or position == len(cases):
                print(f"Processed {position}/{len(cases)} cases")

        report = build_report(cases, results, catalog_inventory)
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_PATH.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(
            f"Report: {REPORT_PATH} "
            f"({report['summary']['overall_pass_count']}/{len(cases)} passed)"
        )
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


def main() -> None:
    import asyncio

    asyncio.run(run_benchmark())


if __name__ == "__main__":
    main()
