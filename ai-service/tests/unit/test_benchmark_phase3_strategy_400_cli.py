"""CLI and dataset-generalization contracts for the strategy benchmark."""

from pathlib import Path

from scripts.benchmark_phase3_strategy_400 import (
    DATASET_PATH,
    REPORT_PATH,
    build_parser,
    build_report,
    evaluate_case,
    load_cases,
)

SERVICE_DIR = Path(__file__).resolve().parents[2]
HOLDOUT_PATH = SERVICE_DIR / "tests/eval/phase3_antibias_holdout_300.jsonl"


def _case(case_id: str, category: str) -> dict:
    return {
        "case_id": case_id,
        "category": category,
        "context_level": "C1",
        "query": f"query {case_id}",
        "expected_requires_retrieval": True,
        "expected_strategies": [],
        "expected_overall_statuses": [],
        "expected_relevant_doc_hints": [],
        "forbidden_brand_hints": [],
        "expect_safety_warning_null": True,
        "expect_ticket_draft": None,
    }


def _actual() -> dict:
    return {
        "requires_retrieval": True,
        "strategy": "single_source",
        "intent": "MANUAL_USAGE",
        "overall_status": "sufficient",
        "citations": [],
        "raw_retrieved_files": [],
        "safety_warning": None,
        "suggested_action": None,
        "schema_valid": {
            "citations": True,
            "safety_warning": True,
            "suggested_action": True,
            "mcp_tool_logs": True,
        },
        "retrieval_errors": {},
    }


def test_parser_keeps_existing_dataset_and_report_defaults():
    args = build_parser().parse_args([])

    assert Path(args.dataset) == DATASET_PATH
    assert Path(args.output) == REPORT_PATH


def test_parser_accepts_dataset_and_output_overrides():
    args = build_parser().parse_args(
        [
            "--dataset",
            "tests/eval/phase3_antibias_holdout_300.jsonl",
            "--output",
            "../docs/benchmarks/phase3_antibias_holdout_300_report.json",
        ]
    )

    assert args.dataset == "tests/eval/phase3_antibias_holdout_300.jsonl"
    assert args.output == "../docs/benchmarks/phase3_antibias_holdout_300_report.json"


def test_load_cases_reads_default_400_dataset():
    cases = load_cases()

    assert len(cases) == 400
    assert cases[0]["case_id"] == "STRAT-001"
    assert cases[-1]["case_id"] == "STRAT-400"


def test_load_cases_accepts_arbitrary_holdout_dataset():
    cases = load_cases(HOLDOUT_PATH)

    assert len(cases) == 300
    assert cases[0]["case_id"] == "ABH-001"
    assert cases[-1]["case_id"] == "ABH-300"


def test_report_categories_are_derived_from_the_loaded_dataset():
    cases = [
        _case("HOLDOUT-A", "holdout_only_category"),
        _case("HOLDOUT-B", "multi_turn_topic_switch_and_ambiguity"),
    ]
    results = [evaluate_case(case, _actual()) for case in cases]
    for index, result in enumerate(results):
        result["latency_ms"] = float(index)

    report = build_report(
        cases,
        results,
        catalog_inventory={"documents": 1, "brands": 1, "models": 1},
        embedding_info={"provider": "test", "model": "test", "dimensions": 1},
        transient_retries=0,
    )

    assert set(report["by_category"]) == {
        "holdout_only_category",
        "multi_turn_topic_switch_and_ambiguity",
    }
    assert report["by_category"]["holdout_only_category"]["total"] == 1


def test_catalog_covered_brand_keeps_not_found_expectation_when_pipeline_finds_nothing():
    case = _case("CATALOG-COVERED-NOT-FOUND", "out_of_scope_ambiguity")
    case.update(
        {
            "query": "Máy giặt Toshiba báo lỗi E74 sửa thế nào?",
            "expected_requires_retrieval": True,
            "expected_strategies": [
                "single_source",
                "clarification",
                "out_of_domain_response",
            ],
            "expected_overall_statuses": ["not_found"],
        }
    )
    actual = _actual()
    actual.update(
        {
            "requires_retrieval": True,
            "strategy": "single_source",
            "overall_status": "not_found",
        }
    )

    result = evaluate_case(
        case,
        actual,
        catalog_brands={"LG", "Panasonic", "Philips", "Toshiba", "TP-Link"},
    )

    assert result["passed"] is True
    assert result["catalog_coverage_override"] is False


def test_catalog_covered_oos_brand_is_evaluated_as_in_scope():
    case = _case("CATALOG-COVERED", "out_of_scope_ambiguity")
    case.update(
        {
            "query": "Chính sách bảo hành máy giặt Toshiba được mấy năm?",
            "expected_requires_retrieval": False,
            "expected_strategies": [
                "clarification",
                "single_source",
                "out_of_domain_response",
            ],
            "expected_overall_statuses": ["not_found"],
            "forbidden_brand_hints": ["LG", "Panasonic", "PHILIPS"],
        }
    )
    actual = _actual()
    actual.update(
        {
            "requires_retrieval": True,
            "strategy": "single_source",
            "overall_status": "sufficient",
            "raw_retrieved_files": ["TOSHIBA.docx"],
            "citations": [{"file_name": "TOSHIBA.docx"}],
        }
    )

    result = evaluate_case(
        case,
        actual,
        catalog_brands={"LG", "Panasonic", "Philips", "Toshiba", "TP-Link"},
    )

    assert result["passed"] is True
    assert result["catalog_coverage_override"] is True


def test_uncovered_oos_brand_keeps_strict_out_of_catalog_expectation():
    case = _case("CATALOG-UNCOVERED", "out_of_scope_ambiguity")
    case.update(
        {
            "query": "Chính sách bảo hành máy giặt Samsung được mấy năm?",
            "expected_requires_retrieval": False,
            "expected_strategies": [
                "clarification",
                "single_source",
                "out_of_domain_response",
            ],
            "expected_overall_statuses": ["not_found"],
        }
    )
    actual = _actual()
    actual.update(
        {
            "requires_retrieval": True,
            "strategy": "single_source",
            "overall_status": "sufficient",
            "raw_retrieved_files": ["TOSHIBA.docx"],
            "citations": [{"file_name": "TOSHIBA.docx"}],
        }
    )

    result = evaluate_case(
        case,
        actual,
        catalog_brands={"LG", "Panasonic", "Philips", "Toshiba", "TP-Link"},
    )

    assert result["passed"] is False
    assert result["catalog_coverage_override"] is False
