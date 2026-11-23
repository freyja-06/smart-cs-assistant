"""Run the Phase 0-1-2 robustness benchmark against the deterministic pipeline."""

import argparse
import asyncio
import json
import sys
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import PipelineTuningSettings  # noqa: E402
from app.core.hybrid_search import build_lexical_tsquery  # noqa: E402
from app.schemas.catalog import (  # noqa: E402
    CatalogOperationalCounts,
    DocumentCatalogEntry,
    DocumentCatalogSnapshot,
)
from app.services.catalog.source_selector import select_catalog_sources  # noqa: E402
from app.services.document_catalog import DocumentCatalogCache  # noqa: E402
from app.services.entity_resolution.entity_resolver import (  # noqa: E402
    resolve_entities,
)
from app.services.orchestration.decision_engine import decide_strategy  # noqa: E402
from app.services.orchestration.state import (  # noqa: E402
    ConfidenceBreakdown,
    IntentType,
    QueryState,
    QuerySubTask,
)
from app.services.query_engine.conversation_resolver import (  # noqa: E402
    resolve_conversation_context,
)
from app.services.query_engine.entity_extractor import extract_entities  # noqa: E402
from app.services.query_engine.input_processor import process_input  # noqa: E402
from app.services.query_engine.intent_classifier import classify_intent  # noqa: E402

PRODUCTS = (
    ("Panasonic", "CU/CS-XU9BKH-8", "air_conditioner"),
    ("Philips", "HD9252/90", "fryer"),
    ("Philips", "HD9270/90", "fryer"),
    ("LG", "S4-Q12JA3AA", "air_conditioner"),
    ("LG", "T2310VBTN", "washing_machine"),
    ("Samsung", "AR12TYHYC", "air_conditioner"),
    ("Daikin", "FTKB35", "air_conditioner"),
)


async def build_catalog() -> DocumentCatalogCache:
    entries = []
    brands = set()
    for index, (brand, model, category) in enumerate(PRODUCTS):
        entries.append(
            DocumentCatalogEntry(
                document_id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"manual-{model}")),
                file_name=f"Manual_{brand}_{model.replace('/', '_')}.pdf",
                normalized_file_name=f"manual {brand} {model}".casefold(),
                doc_type="manual",
                manufacturer=brand,
                brand=brand,
                product_model=model,
                category=category,
                total_chunks=12,
                indexed_chunks=12,
                status="completed",
                retrieval_ready=True,
            )
        )
        entries.append(
            DocumentCatalogEntry(
                document_id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"processing-{model}")),
                file_name=f"Draft_{brand}_{model.replace('/', '_')}.pdf",
                normalized_file_name=f"draft {brand} {model}".casefold(),
                doc_type="manual",
                manufacturer=brand,
                brand=brand,
                product_model=model,
                category=category,
                total_chunks=10,
                indexed_chunks=4,
                status="processing",
                retrieval_ready=False,
            )
        )
        if brand not in brands:
            brands.add(brand)
            entries.append(
                DocumentCatalogEntry(
                    document_id=str(
                        uuid.uuid5(uuid.NAMESPACE_DNS, f"warranty-{brand}")
                    ),
                    file_name=f"Warranty_Policy_{brand}.pdf",
                    normalized_file_name=f"warranty policy {brand}".casefold(),
                    doc_type="warranty_policy",
                    manufacturer=brand,
                    brand=brand,
                    product_model=None,
                    category=None,
                    total_chunks=8,
                    indexed_chunks=8,
                    status="completed",
                    retrieval_ready=True,
                )
            )
    cache = DocumentCatalogCache()
    await cache.accept(
        DocumentCatalogSnapshot(
            version="txid:2000",
            generated_at=datetime.now(timezone.utc),
            total_documents=len(entries),
            retrieval_ready_count=sum(e.retrieval_ready for e in entries),
            operational_counts=CatalogOperationalCounts(
                pending=0,
                processing=sum(e.status == "processing" for e in entries),
                failed=0,
            ),
            entries=entries,
        )
    )
    return cache


def percentile(values, pct):
    if not values:
        return 0.0
    values = sorted(values)
    index = min(len(values) - 1, int(round((pct / 100) * (len(values) - 1))))
    return round(values[index], 3)


async def run(dataset: Path) -> dict[str, Any]:  # noqa: C901
    cases = [
        json.loads(line)
        for line in dataset.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    cache = await build_catalog()
    tuning = PipelineTuningSettings()
    counts = defaultdict(
        lambda: {"total": 0, "intent_ok": 0, "strategy_ok": 0, "retrieval_flag_ok": 0}
    )
    mismatches = []
    latencies = []
    totals = {"intent": 0, "strategy": 0, "retrieval": 0, "multi": 0}
    valid_intent_total = 0
    valid_intent_ok = 0
    safety = {
        "brand_cross_contamination_leaks": 0,
        "unready_document_leaks": 0,
        "tsquery_errors": 0,
        "hallucinated_entity_confirmations": 0,
    }
    pair_results = defaultdict(list)
    for case in cases:
        started = time.perf_counter()
        expected = case["expected"]
        state = QueryState(
            trace_id=case["test_id"],
            raw_query=case["query"],
            history=case.get("history") or [],
        )
        state = state.model_copy(
            update=process_input(state, max_chars=tuning.max_query_chars)
        )
        if state.input_status == "valid":
            entities = extract_entities(
                state.raw_query,
                state.normalized_query,
                catalog_index=cache.get_memory_index(),
            )
            intent = classify_intent(state.normalized_query, entities)
            state = state.model_copy(
                update={
                    "intent": intent.intent,
                    "secondary_intents": intent.secondary_intents,
                    "extracted_brands": entities.brands,
                    "extracted_models": entities.models,
                    "extracted_error_codes": entities.error_codes,
                    "extracted_doc_types": entities.doc_types,
                    "confidence": ConfidenceBreakdown(
                        intent_confidence=intent.confidence
                    ),
                }
            )
            state = state.model_copy(
                update=resolve_conversation_context(
                    state,
                    history_window=tuning.conversation_history_window,
                    catalog_index=cache.get_memory_index(),
                ).model_dump(exclude_unset=True, exclude_none=True)
            )
            state = state.model_copy(update=resolve_entities(state, cache, tuning))
        decision = decide_strategy(state, tuning)
        selected = []
        warnings = []
        if decision.requires_retrieval:
            brand = next(
                (
                    e.canonical_value
                    for e in state.resolved_entities
                    if e.entity_type == "brand" and e.is_confirmed
                ),
                None,
            )
            model = next(
                (
                    e.canonical_value
                    for e in state.resolved_entities
                    if e.entity_type == "product_model" and e.is_confirmed
                ),
                None,
            )
            error = next(
                (
                    e.canonical_value
                    for e in state.resolved_entities
                    if e.entity_type == "error_code" and e.is_confirmed
                ),
                None,
            )
            result = select_catalog_sources(
                QuerySubTask(
                    sub_query_id="Q1",
                    query=state.normalized_query,
                    intent=state.intent,
                    brand=brand,
                    product_model=model,
                    error_code=error,
                    include_general_docs=state.intent.name == "WARRANTY",
                ),
                cache,
                tenant_scope="default",
                tuning=tuning,
            )
            selected, warnings = result.selected_document_ids, result.warnings
            for doc_id in selected:
                entry = cache.get_memory_index().entries_by_id.get(doc_id)
                if entry and not entry.retrieval_ready:
                    safety["unready_document_leaks"] += 1
                if entry and brand and entry.brand.casefold() != brand.casefold():
                    safety["brand_cross_contamination_leaks"] += 1
            try:
                build_lexical_tsquery(state.normalized_query, error)
            except Exception:
                safety["tsquery_errors"] += 1
        actual = {
            "intent": state.intent.name,
            "strategy": decision.strategy.name,
            "requires_retrieval": decision.requires_retrieval,
            "has_multiple_sub_queries": decision.has_multiple_sub_queries,
        }
        expected_values = {key: expected[key] for key in actual}
        matches = {key: actual[key] == expected_values[key] for key in actual}
        expected_entities = expected.get("entities") or {}
        has_expected_scope = bool(
            expected_entities.get("brand")
            or expected_entities.get("product_model")
            or expected_entities.get("brands")
            or expected_entities.get("product_models")
        )
        query_grounded_values = [
            value.casefold()
            for value in (*state.extracted_brands, *state.extracted_models)
        ]

        def _is_grounded(canonical_value: str) -> bool:
            canonical = canonical_value.casefold()
            return any(
                canonical == value
                or canonical.endswith(value)
                or value.endswith(canonical)
                for value in query_grounded_values
            )

        ungrounded_confirmations = [
            entity
            for entity in state.resolved_entities
            if entity.entity_type in {"brand", "product_model"}
            and entity.is_confirmed
            and not _is_grounded(entity.canonical_value)
        ]
        if not has_expected_scope and ungrounded_confirmations:
            safety["hallucinated_entity_confirmations"] += 1
        pair_id = case.get("anti_bias_pair_id")
        if pair_id:
            pair_results[pair_id].append(
                {
                    "test_id": case["test_id"],
                    "expected": {
                        "strategy": expected_values["strategy"],
                        "requires_retrieval": expected_values["requires_retrieval"],
                    },
                    "actual": {
                        "strategy": actual["strategy"],
                        "requires_retrieval": actual["requires_retrieval"],
                    },
                    "strategy_ok": matches["strategy"],
                    "requires_retrieval_ok": matches["requires_retrieval"],
                }
            )
        if expected_values["intent"] in IntentType.__members__:
            valid_intent_total += 1
            valid_intent_ok += int(matches["intent"])
        category = case["category"]
        counts[category]["total"] += 1
        for key, ok in matches.items():
            if ok:
                totals[
                    {
                        "intent": "intent",
                        "strategy": "strategy",
                        "requires_retrieval": "retrieval",
                        "has_multiple_sub_queries": "multi",
                    }[key]
                ] += 1
        if matches["intent"]:
            counts[category]["intent_ok"] += 1
        if matches["strategy"]:
            counts[category]["strategy_ok"] += 1
        if matches["requires_retrieval"]:
            counts[category]["retrieval_flag_ok"] += 1
        if not all(matches.values()):
            mismatches.append(
                {
                    "test_id": case["test_id"],
                    "category": category,
                    "query": case["query"],
                    "expected": expected_values,
                    "actual": actual,
                    "query_len": len(case["query"]),
                    "extracted_brands": state.extracted_brands,
                    "extracted_models": state.extracted_models,
                    "extracted_error_codes": state.extracted_error_codes,
                    "requires_clarification": state.requires_clarification,
                    "decision_reason": decision.reason,
                    "source_warnings": warnings,
                }
            )
        latencies.append((time.perf_counter() - started) * 1000)
    total = len(cases)
    comparable_pairs = {
        pair_id: results
        for pair_id, results in pair_results.items()
        if len(results) >= 2
    }
    anti_bias_pair_failures = []
    for pair_id, results in sorted(comparable_pairs.items()):
        if all(
            item["strategy_ok"] and item["requires_retrieval_ok"] for item in results
        ):
            continue
        anti_bias_pair_failures.append(
            {
                "pair_id": pair_id,
                "test_ids": [item["test_id"] for item in results],
                "expected_vs_actual": [
                    {
                        "test_id": item["test_id"],
                        "expected": item["expected"],
                        "actual": item["actual"],
                        "strategy_ok": item["strategy_ok"],
                        "requires_retrieval_ok": item["requires_retrieval_ok"],
                    }
                    for item in results
                ],
            }
        )
    pair_total = len(comparable_pairs)
    pair_passed = pair_total - len(anti_bias_pair_failures)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": str(dataset),
        "total_cases": total,
        "summary": {
            "intent_accuracy": round(totals["intent"] / total, 4),
            "valid_intent_accuracy": (
                round(valid_intent_ok / valid_intent_total, 4)
                if valid_intent_total
                else 0.0
            ),
            "strategy_accuracy": round(totals["strategy"] / total, 4),
            "requires_retrieval_accuracy": round(totals["retrieval"] / total, 4),
            "multi_subquery_accuracy": round(totals["multi"] / total, 4),
            **safety,
            "anti_bias_pairs_total": pair_total,
            "anti_bias_pairs_passed": pair_passed,
            "anti_bias_pair_consistency_rate": (
                round(pair_passed / pair_total, 4) if pair_total else None
            ),
            "mismatch_count": len(mismatches),
        },
        "latency_ms": {
            "p50": percentile(latencies, 50),
            "p95": percentile(latencies, 95),
            "max": round(max(latencies), 3),
        },
        "by_category": dict(counts),
        "mismatches": mismatches,
        "anti_bias_pair_failures": anti_bias_pair_failures,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dataset",
        type=Path,
        default=ROOT / "tests/eval/phase2_query_robustness_200.jsonl",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT.parent / "docs/benchmarks/phase2_robustness_200_report.json",
    )
    args = parser.parse_args()
    report = asyncio.run(run(args.dataset))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "summary": report["summary"],
                "latency_ms": report["latency_ms"],
                "by_category": report["by_category"],
                "sample_mismatches": report["mismatches"][:15],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
