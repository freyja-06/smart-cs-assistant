"""Offline Phase 1 benchmark runner."""

import argparse
import asyncio
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

AI_SERVICE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_SERVICE_ROOT))
from app.config import PipelineTuningSettings  # noqa: E402
from app.schemas.catalog import (  # noqa: E402
    CatalogOperationalCounts,
    DocumentCatalogEntry,
    DocumentCatalogSnapshot,
)
from app.services.document_catalog import DocumentCatalogCache  # noqa: E402
from app.services.entity_resolution.entity_resolver import (  # noqa: E402
    resolve_entities,
)
from app.services.orchestration.state import (  # noqa: E402
    ConfidenceBreakdown,
    QueryState,
)
from app.services.query_engine.conversation_resolver import (  # noqa: E402
    resolve_conversation_context,
)
from app.services.query_engine.entity_extractor import extract_entities  # noqa: E402
from app.services.query_engine.input_processor import process_input  # noqa: E402
from app.services.query_engine.intent_classifier import classify_intent  # noqa: E402


async def catalog():
    cache = DocumentCatalogCache()
    rows = [
        ("lg", "LG", "T2310VBTN", "washing_machine"),
        ("pan", "Panasonic", "CU/CS-XU9BKH-8", "air_conditioner"),
        ("ph1", "Philips", "HD9252/90", "fryer"),
        ("ph2", "Philips", "HD9270/90", "fryer"),
    ]
    entries = [
        DocumentCatalogEntry(
            document_id=f"doc-{k}",
            file_name=f"Manual_{b}_{m}.pdf",
            normalized_file_name=f"manual {b.lower()} {m.lower()}",
            doc_type="manual",
            manufacturer=b,
            brand=b,
            product_model=m,
            category=c,
            total_chunks=1,
            indexed_chunks=1,
            status="completed",
            retrieval_ready=True,
        )
        for k, b, m, c in rows
    ]
    await cache.accept(
        DocumentCatalogSnapshot(
            version="txid:302",
            generated_at=datetime.now(timezone.utc),
            total_documents=len(entries),
            retrieval_ready_count=len(entries),
            operational_counts=CatalogOperationalCounts(
                pending=0, processing=0, failed=0
            ),
            entries=entries,
        )
    )
    return cache


def pct(xs, p):
    if not xs:
        return 0.0
    ys = sorted(xs)
    return round(ys[min(len(ys) - 1, round((len(ys) - 1) * p / 100))], 3)


def prf(tp, fp, fn):
    pre = tp / (tp + fp) if tp + fp else 1.0
    rec = tp / (tp + fn) if tp + fn else 1.0
    return {
        "precision": round(pre, 4),
        "recall": round(rec, 4),
        "f1": round(2 * pre * rec / (pre + rec), 4) if pre + rec else 0.0,
    }


def load_cases(path):
    cases = [
        json.loads(x)
        for x in path.read_text(encoding="utf-8-sig").splitlines()
        if x.strip()
    ]
    for p in (path.parents[2] / "tmp" / "chat-regression").glob("*.json"):
        try:
            value = json.loads(p.read_text(encoding="utf-8"))
            cases.extend(value if isinstance(value, list) else [value])
        except (OSError, json.JSONDecodeError):
            pass
    return cases


async def run(path, repeat):
    cache = await catalog()
    cfg = PipelineTuningSettings()
    raw = load_cases(path)
    cases = raw * max(1, repeat)
    stages = {
        k: []
        for k in ("layer1_input", "layer2_analyze", "layer3_resolve", "total_phase1")
    }
    correct_intent = correct_clar = 0
    false = confirmed = 0
    counts = {k: [0, 0, 0] for k in ("brand", "product_model", "error_code")}
    for i, c in enumerate(cases):
        start = time.perf_counter()
        state = QueryState(
            trace_id=f"bench-{i}", raw_query=c["query"], history=c.get("history", [])
        )
        t = time.perf_counter()
        state = state.model_copy(
            update=process_input(state, max_chars=cfg.max_query_chars)
        )
        stages["layer1_input"].append((time.perf_counter() - t) * 1000)
        t = time.perf_counter()
        ent = extract_entities(state.raw_query, state.normalized_query)
        ir = classify_intent(state.normalized_query, ent)
        state = state.model_copy(
            update={
                "intent": ir.intent,
                "secondary_intents": ir.secondary_intents,
                "extracted_brands": ent.brands,
                "extracted_models": ent.models,
                "extracted_error_codes": ent.error_codes,
                "extracted_doc_types": ent.doc_types,
                "confidence": ConfidenceBreakdown(intent_confidence=ir.confidence),
            }
        )
        state = state.model_copy(
            update=resolve_conversation_context(
                state, history_window=cfg.conversation_history_window
            ).model_dump(exclude_unset=True, exclude_none=True)
        )
        stages["layer2_analyze"].append((time.perf_counter() - t) * 1000)
        t = time.perf_counter()
        state = state.model_copy(update=resolve_entities(state, cache, cfg))
        stages["layer3_resolve"].append((time.perf_counter() - t) * 1000)
        stages["total_phase1"].append((time.perf_counter() - start) * 1000)
        if state.intent.value == c["expected_intent"]:
            correct_intent += 1
        if state.requires_clarification == c["expected_requires_clarification"]:
            correct_clar += 1
        expected = {
            "brand": set(c.get("expected_brands", [])),
            "product_model": set(c.get("expected_models", [])),
            "error_code": set(c.get("expected_error_codes", [])),
        }
        for typ, exp in expected.items():
            got = {
                e.canonical_value
                for e in state.resolved_entities
                if e.entity_type == typ and e.is_confirmed and e.canonical_value
            }
            tp = len(got & exp)
            fp = len(got - exp)
            fn = len(exp - got)
            counts[typ][0] += tp
            counts[typ][1] += fp
            counts[typ][2] += fn
            false += fp
            confirmed += len(got)
    metrics = {
        "intent_accuracy": round(correct_intent / len(cases), 4),
        "clarification_accuracy": round(correct_clar / len(cases), 4),
        "false_resolution_rate": round(false / confirmed, 4) if confirmed else 0.0,
        "entities": {k: prf(*v) for k, v in counts.items()},
    }
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": str(path),
        "total_runs": len(cases),
        "unique_cases": len(raw),
        "metrics": metrics,
        "latency_ms": {
            k: {"p50": pct(v, 50), "p95": pct(v, 95), "max": round(max(v), 3)}
            for k, v in stages.items()
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--dataset",
        type=Path,
        default=AI_SERVICE_ROOT / "tests/eval/phase1_benchmark.jsonl",
    )
    ap.add_argument("--repeat", type=int, default=10)
    ap.add_argument(
        "--output",
        type=Path,
        default=AI_SERVICE_ROOT.parent / "docs/benchmarks/phase1_report.json",
    )
    a = ap.parse_args()
    report = asyncio.run(run(a.dataset, a.repeat))
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
