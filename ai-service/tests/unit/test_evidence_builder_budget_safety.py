from app.config import PipelineTuningSettings
from app.services.evidence.evidence_builder import build_evidence_items
from app.services.orchestration.state import IntentType, QuerySubTask


def test_budget_round_robin_selects_best_before_document_ordering():
    tasks = [
        QuerySubTask(
            sub_query_id=f"Q{i}", query="query", intent=IntentType.MANUAL_USAGE
        )
        for i in range(1, 4)
    ]
    rows = {
        task.sub_query_id: [
            {
                "chunk_id": f"{task.sub_query_id}-{i}",
                "document_id": "doc",
                "chunk_index": 5 - i,
                "rrf_score": 1 / i,
                "content": "text",
            }
            for i in range(1, 5)
        ]
        for task in tasks
    }
    items, _ = build_evidence_items(
        tasks,
        rows,
        PipelineTuningSettings(max_chunks_per_subquery=4, max_total_context_chunks=8),
    )
    assert [item.sub_query_id for item in items] == ["Q1"] * 3 + ["Q2"] * 3 + ["Q3"] * 2
    assert [
        [item.fusion_rank for item in items if item.sub_query_id == task.sub_query_id]
        for task in tasks
    ] == [[3, 2, 1], [3, 2, 1], [2, 1]]
    assert [item.evidence_id for item in items] == [f"EV-{i:03d}" for i in range(1, 9)]


def test_safety_drops_lowercase_fragment_but_keeps_explicit_warning():
    task = QuerySubTask(
        sub_query_id="Q1", query="query", intent=IntentType.TROUBLESHOOTING
    )
    rows = [
        {
            "chunk_id": "c1",
            "document_id": "doc",
            "content": "để đảm bảo an toàn\nCảnh báo: Ngắt nguồn trước khi sửa chữa.",
        }
    ]
    _, warning = build_evidence_items([task], {"Q1": rows}, PipelineTuningSettings())
    assert warning == "Cảnh báo: Ngắt nguồn trước khi sửa chữa."
