"""Evaluate phase2_final_400.jsonl end-to-end (L1-L6) against live PostgreSQL/pgvector."""

import argparse
import asyncio
import json
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.core.database import AsyncSessionLocal, engine  # noqa: E402
from app.core.dependencies import get_embedding_service  # noqa: E402
from app.schemas.catalog import (  # noqa: E402
    CatalogOperationalCounts,
    DocumentCatalogEntry,
    DocumentCatalogSnapshot,
)
from app.services.catalog.source_selector import select_catalog_sources  # noqa: E402
from app.services.document_catalog import DocumentCatalogCache  # noqa: E402
from app.services.embedding import DeterministicLocalEmbeddingService  # noqa: E402
from app.services.entity_resolution.alias_matcher import normalize_brand  # noqa: E402
from app.services.entity_resolution.entity_resolver import (  # noqa: E402
    resolve_entities,
)
from app.services.orchestration.decision_engine import decide_strategy  # noqa: E402
from app.services.orchestration.state import (  # noqa: E402
    ConfidenceBreakdown,
    IntentType,
    QueryState,
    QueryStrategy,
    QuerySubTask,
    RetrievalRequest,
)
from app.services.query_engine.conversation_resolver import (  # noqa: E402
    resolve_conversation_context,
)
from app.services.query_engine.entity_extractor import extract_entities  # noqa: E402
from app.services.query_engine.input_processor import process_input  # noqa: E402
from app.services.query_engine.intent_classifier import classify_intent  # noqa: E402
from app.services.retrieval.retriever import execute_retrieval_requests  # noqa: E402


async def load_live_catalog_from_db() -> tuple[DocumentCatalogCache, dict[str, Any]]:
    sql = text("""
        SELECT kd.id::text document_id, kd.file_name, kd.doc_type::text doc_type,
               kd.status::text status, p.manufacturer, p.model_code product_model,
               p.category::text category, COUNT(dc.id)::int total_chunks,
               COUNT(dc.id) FILTER (WHERE dc.embedding IS NOT NULL)::int indexed_chunks,
               COALESCE(ARRAY_AGG(DISTINCT dc.metadata->>'section_title')
                 FILTER (WHERE dc.metadata->>'section_title' IS NOT NULL), ARRAY[]::text[]) section_titles
        FROM knowledge_documents kd LEFT JOIN products p ON p.id = kd.product_id
        LEFT JOIN document_chunks dc ON dc.document_id = kd.id
        GROUP BY kd.id, p.manufacturer, p.model_code, p.category
    """)
    async with AsyncSessionLocal() as session:
        rows = (await session.execute(sql)).mappings().all()
    entries = []
    for row in rows:
        ready = (
            row["status"] == "completed"
            and row["total_chunks"] > 0
            and row["indexed_chunks"] == row["total_chunks"]
        )
        entries.append(
            DocumentCatalogEntry(
                document_id=row["document_id"],
                file_name=row["file_name"],
                normalized_file_name=row["file_name"].casefold(),
                doc_type=row["doc_type"],
                manufacturer=row["manufacturer"],
                brand=row["manufacturer"] or normalize_brand(row["file_name"]),
                product_model=row["product_model"],
                category=row["category"],
                section_titles=list(row["section_titles"] or []),
                total_chunks=row["total_chunks"],
                indexed_chunks=row["indexed_chunks"],
                status=row["status"],
                retrieval_ready=ready,
            )
        )
    snapshot = DocumentCatalogSnapshot(
        version="txid:1",
        generated_at=datetime.now(timezone.utc),
        total_documents=len(entries),
        retrieval_ready_count=sum(e.retrieval_ready for e in entries),
        operational_counts=CatalogOperationalCounts(
            pending=sum(e.status == "pending" for e in entries),
            processing=sum(e.status == "processing" for e in entries),
            failed=sum(e.status == "failed" for e in entries),
        ),
        entries=entries,
    )
    cache = DocumentCatalogCache()
    await cache.accept(snapshot)
    index = cache.get_memory_index()
    return cache, {
        "total_documents": len(entries),
        "retrieval_ready_count": snapshot.retrieval_ready_count,
        "brands": sorted(index.brands_set),
        "models": sorted(index.models_set),
    }


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    return round(
        values[min(len(values) - 1, int(round((pct / 100) * (len(values) - 1))))], 3
    )


def prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": (
            round(2 * precision * recall / (precision + recall), 4)
            if precision + recall
            else 0.0
        ),
    }


def subtasks(state: QueryState, strategy: QueryStrategy) -> list[QuerySubTask]:
    values = {
        kind: [
            e.canonical_value
            for e in state.resolved_entities
            if e.entity_type == kind and e.is_confirmed and e.canonical_value
        ]
        for kind in ("brand", "product_model", "error_code")
    }
    common = {
        "intent": state.intent,
        "brand": values["brand"][0] if values["brand"] else None,
        "error_code": values["error_code"][0] if values["error_code"] else None,
        "include_general_docs": state.intent == IntentType.WARRANTY,
    }
    if strategy == QueryStrategy.MULTI_SOURCE and len(values["product_model"]) >= 2:
        return [
            QuerySubTask(
                sub_query_id=f"Q{i}",
                query=state.normalized_query,
                product_model=model,
                **common,
            )
            for i, model in enumerate(values["product_model"][:4], 1)
        ]
    return [
        QuerySubTask(
            sub_query_id="Q1",
            query=state.normalized_query,
            product_model=(
                values["product_model"][0] if values["product_model"] else None
            ),
            **common,
        )
    ]


async def run(  # noqa: C901
    dataset: Path, with_db_retrieval: bool, embedding_mode: str, top_k: int
) -> dict[str, Any]:
    settings = get_settings()
    tuning = settings.pipeline_tuning
    cache, inventory = await load_live_catalog_from_db()
    index = cache.get_memory_index()
    embedding = None
    if with_db_retrieval:
        embedding = (
            DeterministicLocalEmbeddingService(settings)
            if embedding_mode == "local"
            else get_embedding_service()
        )
    cases = [
        json.loads(line)
        for line in dataset.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    totals = defaultdict(int)
    by_intent = defaultdict(lambda: defaultdict(int))
    entities = {
        key: defaultdict(int) for key in ("brand", "product_model", "error_code")
    }
    pairs = defaultdict(list)
    mismatches = []
    error_samples = []
    l15, l6 = [], []
    for case in cases:
        started = time.perf_counter()
        state = QueryState(
            trace_id=case["id"],
            raw_query=case["query"],
            history=case.get("conversation_history") or [],
        )
        state = state.model_copy(
            update=process_input(state, max_chars=tuning.max_query_chars)
        )
        if state.input_status == "valid":
            ent = extract_entities(
                state.raw_query, state.normalized_query, catalog_index=index
            )
            intent = classify_intent(state.normalized_query, ent)
            state = state.model_copy(
                update={
                    "intent": intent.intent,
                    "secondary_intents": intent.secondary_intents,
                    "extracted_brands": ent.brands,
                    "extracted_models": ent.models,
                    "extracted_error_codes": ent.error_codes,
                    "extracted_doc_types": ent.doc_types,
                    "confidence": ConfidenceBreakdown(
                        intent_confidence=intent.confidence
                    ),
                }
            )
            conv = resolve_conversation_context(
                state,
                history_window=tuning.conversation_history_window,
                catalog_index=index,
            )
            state = state.model_copy(
                update=conv.model_dump(exclude_unset=True, exclude_none=True)
            )
            state = state.model_copy(update=resolve_entities(state, cache, tuning))
        decision = decide_strategy(state, tuning)
        selected, requests, unready = [], [], 0
        if decision.requires_retrieval:
            for sub in subtasks(state, decision.strategy):
                selected_source = select_catalog_sources(
                    sub, cache, tenant_scope="default", tuning=tuning
                )
                selected.extend(
                    x
                    for x in selected_source.selected_document_ids
                    if x not in selected
                )
                unready += sum(
                    not index.entries_by_id[x].retrieval_ready
                    for x in selected_source.selected_document_ids
                    if x in index.entries_by_id
                )
                if with_db_retrieval and selected_source.selected_document_ids:
                    requests.append(
                        RetrievalRequest(
                            sub_query_id=sub.sub_query_id,
                            query=sub.query,
                            document_ids=selected_source.selected_document_ids,
                            brand=sub.brand,
                            product_model=sub.product_model,
                            error_code=sub.error_code,
                            document_types=selected_source.matched_doc_types,
                            include_general_docs=sub.include_general_docs,
                            top_k=top_k,
                        )
                    )
        l15.append((time.perf_counter() - started) * 1000)
        rows = []
        errors = {}
        if with_db_retrieval and requests:
            started = time.perf_counter()
            outcome = await execute_retrieval_requests(
                requests, embedding_service=embedding, tuning=tuning
            )
            l6.append((time.perf_counter() - started) * 1000)
            rows = [row for result in outcome.results.values() for row in result]
            errors = outcome.errors
            if errors:
                totals["retrieval_errors"] += 1
                if len(error_samples) < 10:
                    error_samples.append({"id": case["id"], "errors": errors})
        expected = case["expected_entities"] or {}
        actual = {
            key: {
                (e.canonical_value or e.original_value).casefold()
                for e in state.resolved_entities
                if e.entity_type == key and e.is_confirmed
            }
            for key in ("brand", "product_model", "error_code")
        }
        gold = {
            "brand": {str(x).casefold() for x in expected.get("all_manufacturers", [])},
            "product_model": {
                str(x).casefold() for x in expected.get("all_model_codes", [])
            },
            "error_code": {
                str(x).casefold() for x in expected.get("all_error_codes", [])
            },
        }
        for key in actual:
            entities[key]["tp"] += len(actual[key] & gold[key])
            entities[key]["fp"] += len(actual[key] - gold[key])
            entities[key]["fn"] += len(gold[key] - actual[key])
        layer6 = case["layer6"]
        should = bool(layer6["should_retrieve"])
        expected_intent = case["expected_intent"]
        intent_ok = state.intent.value == expected_intent
        retrieve_ok = decision.requires_retrieval == should
        src_gold = layer6["source_selection_gold"]
        selected_set = set(selected)
        source_hit = set(src_gold.get("expected_source_document_ids", [])).issubset(
            selected_set
        )
        source_ok = source_hit
        db_warn = bool(case.get("metadata", {}).get("db_linkage_warning", False))
        if src_gold.get("expected_source_document_ids") and not db_warn:
            totals["source_nonwarn_total"] += 1
            totals["source_nonwarn_hits"] += source_hit
        forbidden = selected_set & set(
            src_gold.get("forbidden_source_document_ids", [])
        )
        source_ok = source_ok and not forbidden
        if src_gold.get("forbidden_source_document_ids"):
            totals["forbidden_total"] += 1
            totals["forbidden_leaks"] += bool(forbidden)
            if not db_warn:
                totals["forbidden_nonwarn_total"] += 1
                totals["forbidden_nonwarn_leaks"] += bool(forbidden)
        if not expected.get("all_manufacturers") and not expected.get(
            "all_model_codes"
        ):
            grounded = {
                value.casefold()
                for value in (*state.extracted_brands, *state.extracted_models)
            }
            if any(
                value not in grounded for values in actual.values() for value in values
            ):
                totals["hallucinated_entities"] += 1
        totals["total"] += 1
        totals["intent_ok"] += intent_ok
        totals["should_ret_ok"] += retrieve_ok
        totals["unready_leaks"] += unready
        if not should and decision.requires_retrieval:
            totals["false_retrievals"] += 1
        if case.get("metadata", {}).get("is_noisy"):
            totals["noisy_total"] += 1
            totals["noisy_ok"] += intent_ok
        else:
            totals["clean_total"] += 1
            totals["clean_ok"] += intent_ok
        bucket = by_intent[expected_intent]
        bucket["total"] += 1
        bucket["intent_ok"] += intent_ok
        bucket["should_ret_ok"] += retrieve_ok
        if src_gold.get("expected_source_document_ids"):
            bucket["src_total"] += 1
            bucket["src_hit"] += source_hit
        pair = (case.get("anti_bias") or {}).get("contrastive_pair_id")
        if pair:
            pairs[pair].append(intent_ok and retrieve_ok and source_ok)
        if not (intent_ok and retrieve_ok and source_ok):
            mismatches.append(
                {
                    "id": case["id"],
                    "query": case["query"],
                    "expected_intent": expected_intent,
                    "actual_intent": state.intent.value,
                    "strategy": decision.strategy.value,
                    "should_retrieve": should,
                    "actual_requires_retrieval": decision.requires_retrieval,
                    "source_ok": source_ok,
                    "forbidden_leaked": bool(forbidden),
                    "db_linkage_warning": case.get("metadata", {}).get(
                        "db_linkage_warning", False
                    ),
                }
            )
        if layer6["should_retrieve"] and layer6["retrieval_gold"].get(
            "expected_chunk_ids"
        ):
            totals["retrieval_total"] += 1
            ids = [str(row.get("chunk_id")) for row in rows]
            docs = {str(row.get("document_id")) for row in rows}
            gold_ret = layer6["retrieval_gold"]
            doc_hit = bool(set(gold_ret.get("expected_document_ids", [])) & docs)
            chunk_hit = bool(set(gold_ret.get("expected_chunk_ids", [])) & set(ids))
            totals["doc_hits"] += doc_hit
            totals["chunk_hits"] += chunk_hit
            if not db_warn:
                totals["doc_nonwarn_hits"] += doc_hit
                totals["chunk_nonwarn_hits"] += chunk_hit
            if not errors and not rows:
                totals["retrieval_empty"] += 1
            if not db_warn:
                totals["retrieval_nonwarn_total"] += 1
            primary = gold_ret.get("primary_chunk_id")
            if primary in ids:
                mrr = 1 / (ids.index(primary) + 1)
                totals["mrr"] += mrr
                if not db_warn:
                    totals["mrr_nonwarn"] += mrr
    await engine.dispose()
    ent = {
        key: prf(**{k: values[k] for k in ("tp", "fp", "fn")})
        for key, values in entities.items()
    }
    pair_values = [values for values in pairs.values() if len(values) >= 2]
    source_total = sum(v["src_total"] for v in by_intent.values())
    source_hits = sum(v["src_hit"] for v in by_intent.values())
    retrieval_total = totals["retrieval_total"]
    summary = {
        "intent_accuracy": totals["intent_ok"] / totals["total"],
        "should_retrieve_accuracy": totals["should_ret_ok"] / totals["total"],
        "false_retrieval_rate": totals["false_retrievals"]
        / max(1, sum(1 for c in cases if not c["layer6"]["should_retrieve"])),
        "entity_macro_f1": sum(v["f1"] for v in ent.values()) / 3,
        "entity_by_type": ent,
        "clean_intent_accuracy": totals["clean_ok"] / max(1, totals["clean_total"]),
        "noisy_intent_accuracy": totals["noisy_ok"] / max(1, totals["noisy_total"]),
        "typo_robustness_gap": totals["clean_ok"] / max(1, totals["clean_total"])
        - totals["noisy_ok"] / max(1, totals["noisy_total"]),
        "contrastive_pairs_passed": sum(all(v) for v in pair_values),
        "contrastive_pairs_total": len(pair_values),
        "contrastive_pair_consistency_rate": (
            sum(all(v) for v in pair_values) / len(pair_values) if pair_values else None
        ),
        "source_selection_recall": source_hits / source_total if source_total else 0,
        "source_selection_recall_excl_db_warn": (
            totals["source_nonwarn_hits"] / totals["source_nonwarn_total"]
            if totals["source_nonwarn_total"]
            else None
        ),
        "forbidden_source_leaks_excl_db_warn": totals["forbidden_nonwarn_leaks"],
        "forbidden_source_leak_rate_excl_db_warn": (
            totals["forbidden_nonwarn_leaks"] / totals["forbidden_nonwarn_total"]
            if totals["forbidden_nonwarn_total"]
            else None
        ),
        "retrieval_error_count": totals["retrieval_errors"],
        "retrieval_error_samples": error_samples,
        "forbidden_source_leaks": totals["forbidden_leaks"],
        "forbidden_source_leak_rate": (
            totals["forbidden_leaks"] / totals["forbidden_total"]
            if totals["forbidden_total"]
            else None
        ),
        "unready_document_leaks": totals["unready_leaks"],
        "hallucinated_entity_confirmations": totals["hallucinated_entities"],
        "retrieval_doc_recall_excl_db_warn": (
            totals["doc_nonwarn_hits"] / totals["retrieval_nonwarn_total"]
            if totals["retrieval_nonwarn_total"]
            else None
        ),
        "retrieval_chunk_recall_excl_db_warn": (
            totals["chunk_nonwarn_hits"] / totals["retrieval_nonwarn_total"]
            if totals["retrieval_nonwarn_total"]
            else None
        ),
        "retrieval_primary_mrr_excl_db_warn": (
            totals["mrr_nonwarn"] / totals["retrieval_nonwarn_total"]
            if totals["retrieval_nonwarn_total"]
            else None
        ),
        "retrieval_doc_recall_at_k": (
            totals["doc_hits"] / retrieval_total if retrieval_total else None
        ),
        "retrieval_chunk_recall_at_k": (
            totals["chunk_hits"] / retrieval_total if retrieval_total else None
        ),
        "retrieval_primary_mrr_at_k": (
            totals["mrr"] / retrieval_total if retrieval_total else None
        ),
        "retrieval_empty_rate": (
            totals["retrieval_empty"] / retrieval_total if retrieval_total else None
        ),
        "mismatch_count": len(mismatches),
    }
    group_fields = (
        "expected_intent",
        "actual_intent",
        "should_retrieve",
        "actual_requires_retrieval",
        "source_ok",
        "forbidden_leaked",
        "db_linkage_warning",
    )
    group_counts = Counter(
        tuple(item[field] for field in group_fields) for item in mismatches
    )
    top_groups = [
        {
            **dict(zip(group_fields, key)),
            "count": count,
            "example_ids": [
                item["id"]
                for item in mismatches
                if tuple(item[field] for field in group_fields) == key
            ][:2],
        }
        for key, count in group_counts.most_common(15)
    ]
    return {
        "top_mismatch_groups": top_groups,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": str(dataset),
        "total_cases": len(cases),
        "db_inventory": inventory,
        "with_db_retrieval": with_db_retrieval,
        "embedding_mode": embedding_mode,
        "summary": summary,
        "latency_ms": {
            "l1_l5_ram": {
                "p50": percentile(l15, 50),
                "p95": percentile(l15, 95),
                "max": round(max(l15), 3),
            },
            "l6_postgres_hybrid": {
                "p50": percentile(l6, 50),
                "p95": percentile(l6, 95),
                "max": round(max(l6), 3) if l6 else None,
            },
        },
        "by_intent": {
            key: {
                "total": value["total"],
                "intent_acc": value["intent_ok"] / value["total"],
                "should_ret_acc": value["should_ret_ok"] / value["total"],
                "source_recall": (
                    value["src_hit"] / value["src_total"]
                    if value["src_total"]
                    else None
                ),
            }
            for key, value in sorted(by_intent.items())
        },
        "sample_mismatches": mismatches[:30],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dataset", type=Path, default=ROOT / "tests/eval/phase2_final_400.jsonl"
    )
    parser.add_argument("--with-db-retrieval", action="store_true")
    parser.add_argument(
        "--embedding-provider", choices=("default", "local"), default="default"
    )
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT.parent / "docs/benchmarks/phase2_final_400_report.json",
    )
    args = parser.parse_args()
    report = asyncio.run(
        run(args.dataset, args.with_db_retrieval, args.embedding_provider, args.top_k)
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "db_inventory": report["db_inventory"],
                "summary": report["summary"],
                "latency_ms": report["latency_ms"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
