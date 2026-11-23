"""Vietnamese Noisy Query Benchmark (240 cases) — 6 metrics + noise/category breakdown."""

import argparse
import asyncio
import json
import re
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

AI_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from app.config import PipelineTuningSettings  # noqa: E402
from app.services.catalog.source_selector import select_catalog_sources  # noqa: E402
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
from app.services.query_engine.query_normalizer import (  # noqa: E402
    strip_vietnamese_diacritics,
)

from scripts.benchmark_phase2_robustness import (  # noqa: E402
    build_catalog as build_robustness_catalog,
)

_ABBREV_RE = re.compile(
    r"\b(?:ko|k|kh|dc|đc|ntn|tn|bh|sp|ktv|nv|mk|mn|j|vs|tl|sd|hdsd|ck|đh)\b",
    re.IGNORECASE | re.UNICODE,
)


def classify_noise_level(query: str) -> str:
    """Bucket each query by Vietnamese diacritic loss and abbreviation/teen-code noise."""
    has_diacritics = any(ord(ch) > 127 for ch in query)
    has_abbrev = bool(_ABBREV_RE.search(query))
    if not has_diacritics and has_abbrev:
        return "L3_unaccented_plus_abbrev"
    if not has_diacritics:
        return "L2_unaccented_no_diacritics"
    if has_abbrev:
        return "L2_diacritics_plus_abbrev"
    return "L1_diacritics_with_typo"


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 3)


def _prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    precision = tp / (tp + fp) if (tp + fp) > 0 else 1.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 1.0
    f1 = (
        2 * precision * recall / (precision + recall)
        if (precision + recall) > 0
        else 0.0
    )
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def _norm_model_for_eval(value: str) -> str:
    v = value.strip().casefold()
    if v == "cu/cs-xu9bkh-8":
        return "cs-xu9bkh-8"
    return v


def _is_entity_grounded(value: str, query: str) -> bool:
    """True when the confirmed value is explicitly present in the user's query."""
    value_cf = value.strip().casefold()
    if not value_cf:
        return False
    query_cf = query.casefold()
    if value_cf in query_cf:
        return True
    value_folded = strip_vietnamese_diacritics(_norm_model_for_eval(value))
    query_folded = strip_vietnamese_diacritics(query_cf)
    if value_folded and value_folded in query_folded:
        return True
    tail = value_folded.split("/")[-1]
    return len(tail) >= 4 and tail in query_folded


def _expected_entity_sets(expected: dict[str, Any]) -> dict[str, set[str]]:
    ent = expected.get("entities") or {}
    brands: set[str] = set()
    models: set[str] = set()
    errors: set[str] = set()

    if ent.get("brand"):
        brands.add(str(ent["brand"]).strip().casefold())
    for b in ent.get("brands") or []:
        brands.add(str(b).strip().casefold())

    if ent.get("product_model"):
        models.add(_norm_model_for_eval(str(ent["product_model"])))
    for m in ent.get("product_models") or []:
        models.add(_norm_model_for_eval(str(m)))

    if ent.get("error_code"):
        errors.add(str(ent["error_code"]).strip().casefold())
    for e in ent.get("error_codes") or []:
        errors.add(str(e).strip().casefold())

    return {"brand": brands, "product_model": models, "error_code": errors}


def _load_clean_baseline(clean_report_path: Path | None) -> dict[str, float | None]:
    if not clean_report_path or not clean_report_path.is_file():
        return {"intent_accuracy": None, "strategy_accuracy": None}
    data = json.loads(clean_report_path.read_text(encoding="utf-8"))
    summary = data.get("summary") or {}
    return {
        "intent_accuracy": summary.get("intent_accuracy"),
        "strategy_accuracy": summary.get("strategy_accuracy"),
    }


async def run_noisy_benchmark(  # noqa: C901
    dataset_path: Path, clean_report_path: Path | None
) -> dict[str, Any]:
    cache = await build_robustness_catalog()
    tuning = PipelineTuningSettings()
    cases = [
        json.loads(line)
        for line in dataset_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    latencies: list[float] = []
    intent_ok = 0
    strategy_ok = 0
    false_entity_confirmations = 0
    false_retrievals = 0
    expected_no_retrieval_total = 0
    cross_brand_leaks = 0
    unready_leaks = 0

    entity_counts = {
        "brand": {"tp": 0, "fp": 0, "fn": 0},
        "product_model": {"tp": 0, "fp": 0, "fn": 0},
        "error_code": {"tp": 0, "fp": 0, "fn": 0},
    }
    by_noise: dict[str, dict[str, int]] = defaultdict(
        lambda: {"total": 0, "intent_ok": 0, "strategy_ok": 0, "false_retrieval": 0}
    )
    by_category: dict[str, dict[str, int]] = defaultdict(
        lambda: {"total": 0, "intent_ok": 0, "strategy_ok": 0, "false_retrieval": 0}
    )
    mismatches: list[dict[str, Any]] = []

    for case in cases:
        tid = case["test_id"]
        cat = case["category"]
        query = case["query"]
        exp = case["expected"]
        noise_level = classify_noise_level(query)

        t0 = time.perf_counter()
        state = QueryState(
            trace_id=tid,
            raw_query=query,
            history=case.get("history") or [],
        )
        state = state.model_copy(
            update=process_input(state, max_chars=tuning.max_query_chars)
        )
        if state.input_status == "valid":
            ent = extract_entities(
                state.raw_query,
                state.normalized_query,
                catalog_index=cache.get_memory_index(),
            )
            intent_res = classify_intent(state.normalized_query, ent)
            state = state.model_copy(
                update={
                    "intent": intent_res.intent,
                    "secondary_intents": intent_res.secondary_intents,
                    "extracted_brands": ent.brands,
                    "extracted_models": ent.models,
                    "extracted_error_codes": ent.error_codes,
                    "extracted_doc_types": ent.doc_types,
                    "confidence": ConfidenceBreakdown(
                        intent_confidence=intent_res.confidence
                    ),
                }
            )
            conv = resolve_conversation_context(
                state,
                history_window=tuning.conversation_history_window,
                catalog_index=cache.get_memory_index(),
            )
            state = state.model_copy(
                update=conv.model_dump(exclude_unset=True, exclude_none=True)
            )
            res = resolve_entities(state, cache, tuning)
            state = state.model_copy(update=res)

        decision = decide_strategy(state, tuning)

        if decision.requires_retrieval:
            confirmed_brand = next(
                (
                    e.canonical_value
                    for e in state.resolved_entities
                    if e.entity_type == "brand" and e.is_confirmed
                ),
                None,
            )
            confirmed_model = next(
                (
                    e.canonical_value
                    for e in state.resolved_entities
                    if e.entity_type == "product_model" and e.is_confirmed
                ),
                None,
            )
            confirmed_err = next(
                (
                    e.canonical_value
                    for e in state.resolved_entities
                    if e.entity_type == "error_code" and e.is_confirmed
                ),
                None,
            )
            sub = QuerySubTask(
                sub_query_id="Q1",
                query=state.normalized_query,
                intent=state.intent,
                brand=confirmed_brand,
                product_model=confirmed_model,
                error_code=confirmed_err,
                include_general_docs=(state.intent == IntentType.WARRANTY),
            )
            sel = select_catalog_sources(
                sub, cache, tenant_scope="default", tuning=tuning
            )
            index = cache.get_memory_index()
            for doc_id in sel.selected_document_ids:
                entry = index.entries_by_id.get(doc_id)
                if not entry:
                    continue
                if not entry.retrieval_ready:
                    unready_leaks += 1
                if confirmed_brand:
                    eb = (entry.brand or entry.manufacturer or "").casefold()
                    if eb and eb != confirmed_brand.casefold():
                        cross_brand_leaks += 1

        latencies.append((time.perf_counter() - t0) * 1000.0)

        i_ok = state.intent.name == exp["intent"]
        s_ok = decision.strategy.name == exp["strategy"]
        intent_ok += int(i_ok)
        strategy_ok += int(s_ok)

        is_false_ret = False
        if not exp["requires_retrieval"]:
            expected_no_retrieval_total += 1
            if decision.requires_retrieval:
                false_retrievals += 1
                is_false_ret = True

        # Entity Extraction F1 (comparing resolved canonical values against expected)
        exp_sets = _expected_entity_sets(exp)

        actual_sets = {
            "brand": {
                (e.canonical_value or e.original_value).strip().casefold()
                for e in state.resolved_entities
                if e.entity_type == "brand"
            },
            "product_model": {
                _norm_model_for_eval(e.canonical_value or e.original_value)
                for e in state.resolved_entities
                if e.entity_type == "product_model"
            },
            "error_code": {
                (e.canonical_value or e.original_value).strip().casefold()
                for e in state.resolved_entities
                if e.entity_type == "error_code"
            },
        }
        for etype in ("brand", "product_model", "error_code"):
            tp = len(actual_sets[etype] & exp_sets[etype])
            fp = len(actual_sets[etype] - exp_sets[etype])
            fn = len(exp_sets[etype] - actual_sets[etype])
            entity_counts[etype]["tp"] += tp
            entity_counts[etype]["fp"] += fp
            entity_counts[etype]["fn"] += fn

        # False Entity Confirmation (EHR): a confirmed brand/model that is neither
        # expected nor grounded in the user's own words (hallucinated scope).
        confirmed_bm = [
            e
            for e in state.resolved_entities
            if e.entity_type in {"brand", "product_model"} and e.is_confirmed
        ]
        if confirmed_bm:
            for e in confirmed_bm:
                value = e.canonical_value or e.original_value or ""
                norm_val = (
                    _norm_model_for_eval(value)
                    if e.entity_type == "product_model"
                    else value.casefold()
                )
                expected_brand = norm_val in exp_sets["brand"]
                if expected_brand or _is_entity_grounded(value, query):
                    continue
                false_entity_confirmations += 1
                break

        for bucket in (by_noise[noise_level], by_category[cat]):
            bucket["total"] += 1
            bucket["intent_ok"] += int(i_ok)
            bucket["strategy_ok"] += int(s_ok)
            bucket["false_retrieval"] += int(is_false_ret)

        if not (i_ok and s_ok):
            mismatches.append(
                {
                    "test_id": tid,
                    "category": cat,
                    "noise_level": noise_level,
                    "query": query,
                    "expected_intent": exp["intent"],
                    "actual_intent": state.intent.name,
                    "expected_strategy": exp["strategy"],
                    "actual_strategy": decision.strategy.name,
                    "decision_reason": decision.reason,
                    "extracted_brands": state.extracted_brands,
                    "extracted_models": state.extracted_models,
                    "extracted_error_codes": state.extracted_error_codes,
                }
            )

    total = len(cases)
    noisy_intent_acc = round(intent_ok / total, 4) if total else 0.0
    noisy_strategy_acc = round(strategy_ok / total, 4) if total else 0.0
    false_ret_rate = (
        round(false_retrievals / expected_no_retrieval_total, 4)
        if expected_no_retrieval_total
        else 0.0
    )

    ent_metrics = {k: _prf(v["tp"], v["fp"], v["fn"]) for k, v in entity_counts.items()}
    macro_entity_f1 = round(
        sum(m["f1"] for m in ent_metrics.values()) / len(ent_metrics), 4
    )

    clean = _load_clean_baseline(clean_report_path)
    intent_gap = (
        round(clean["intent_accuracy"] - noisy_intent_acc, 4)
        if clean["intent_accuracy"] is not None
        else None
    )
    strategy_gap = (
        round(clean["strategy_accuracy"] - noisy_strategy_acc, 4)
        if clean["strategy_accuracy"] is not None
        else None
    )

    def _format_group(group: dict[str, dict[str, int]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in sorted(group.items()):
            t = v["total"] or 1
            out[k] = {
                "total": v["total"],
                "intent_accuracy": round(v["intent_ok"] / t, 4),
                "strategy_accuracy": round(v["strategy_ok"] / t, 4),
                "false_retrievals": v["false_retrieval"],
            }
        return out

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": str(dataset_path),
        "total_cases": total,
        "metrics": {
            "noisy_intent_accuracy": noisy_intent_acc,
            "noisy_strategy_accuracy": noisy_strategy_acc,
            "entity_extraction_macro_f1": macro_entity_f1,
            "entity_extraction_by_type": ent_metrics,
            "typo_robustness_gap": {
                "clean_baseline_source": (
                    str(clean_report_path) if clean_report_path else None
                ),
                "clean_intent_accuracy": clean["intent_accuracy"],
                "clean_strategy_accuracy": clean["strategy_accuracy"],
                "intent_gap": intent_gap,
                "strategy_gap": strategy_gap,
            },
            "false_entity_confirmations": false_entity_confirmations,
            "false_retrieval_count": false_retrievals,
            "false_retrieval_rate": false_ret_rate,
            "brand_cross_contamination_leaks": cross_brand_leaks,
            "unready_document_leaks": unready_leaks,
        },
        "latency_ms": {
            "p50": _percentile(latencies, 50),
            "p95": _percentile(latencies, 95),
            "max": round(max(latencies), 3) if latencies else 0.0,
        },
        "by_noise_level": _format_group(by_noise),
        "by_category": _format_group(by_category),
        "mismatch_count": len(mismatches),
        "sample_mismatches": mismatches[:30],
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run Vietnamese Noisy Query Benchmark (240 cases)."
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=AI_SERVICE_ROOT / "tests/eval/chatbot_typo_benchmark_240.jsonl",
    )
    parser.add_argument(
        "--clean-baseline",
        type=Path,
        default=AI_SERVICE_ROOT.parent
        / "docs/benchmarks/phase2_robustness_200_report.json",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=AI_SERVICE_ROOT.parent
        / "docs/benchmarks/vietnamese_noisy_240_report.json",
    )
    args = parser.parse_args()

    report = asyncio.run(run_noisy_benchmark(args.dataset, args.clean_baseline))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "metrics": report["metrics"],
                "latency_ms": report["latency_ms"],
                "by_noise_level": report["by_noise_level"],
                "by_category": report["by_category"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
