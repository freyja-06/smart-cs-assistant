from scripts.benchmark_phase3_user_sim_100 import (
    build_report,
    evaluate_case,
    load_cases,
)


def _expected(**overrides):
    expected = {
        "case_id": "USIM-001",
        "category": "manual_usage_clean",
        "query": "query",
        "expected_requires_retrieval": True,
        "expected_strategies": ["single_source"],
        "expected_intents": ["MANUAL_USAGE"],
        "expected_overall_statuses": ["sufficient"],
        "expected_citation_file_hints": ["manual.pdf"],
        "forbidden_brand_file_hints": ["other.pdf"],
        "expect_safety_warning_null": True,
        "expect_ticket_draft": None,
    }
    expected.update(overrides)
    return expected


def _actual(**overrides):
    actual = {
        "requires_retrieval": True,
        "strategy": "single_source",
        "intent": "MANUAL_USAGE",
        "overall_status": "sufficient",
        "citations": [{"file_name": "MANUAL.pdf", "page_number": 1}],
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
    actual.update(overrides)
    return actual


def test_evaluate_case_accepts_full_pass():
    result = evaluate_case(_expected(), _actual())

    assert result["passed"] is True
    assert result["failed_checks"] == []


def test_evaluate_case_reports_all_applicable_failures():
    actual = _actual(
        requires_retrieval=False,
        strategy="multi_source",
        intent="WARRANTY",
        overall_status="not_found",
        citations=[],
        safety_warning="warning",
        suggested_action={"action": "create_ticket", "proposal_id": "p1"},
        retrieval_errors={"Q1": "timeout"},
    )

    result = evaluate_case(
        _expected(
            expect_safety_warning_null=True,
            expect_ticket_draft=True,
        ),
        actual,
    )

    assert result["passed"] is False
    assert result["failed_checks"] == [
        "retrieval_match",
        "strategy_match",
        "intent_match",
        "status_match",
        "citation_hit",
        "safety_warning_ok",
        "ticket_ok",
        "retrieval_errors",
    ]


def test_evaluate_case_detects_forbidden_brand_leak():
    actual = _actual(
        citations=[
            {"file_name": "MANUAL.pdf", "page_number": 1},
            {"file_name": "OTHER.pdf", "page_number": 2},
        ]
    )

    result = evaluate_case(_expected(), actual)

    assert result["passed"] is False
    assert result["failed_checks"] == ["forbidden_leak"]


def test_evaluate_case_allows_out_of_catalog_brand_when_no_evidence_leaks():
    expected = _expected(
        case_id="USIM-099",
        expected_requires_retrieval=False,
        expected_strategies=[
            "clarification",
            "single_source",
            "out_of_domain_response",
        ],
        expected_intents=["WARRANTY", "OUT_OF_DOMAIN"],
        expected_overall_statuses=["not_found"],
        expected_citation_file_hints=[],
        forbidden_brand_file_hints=["LG", "Panasonic", "PHILIPS"],
    )

    for requires_retrieval in (False, True):
        actual = _actual(
            requires_retrieval=requires_retrieval,
            strategy="out_of_domain_response",
            intent="OUT_OF_DOMAIN",
            overall_status="not_found",
            citations=[],
        )
        result = evaluate_case(expected, actual)
        assert result["passed"] is True
        assert result["failed_checks"] == []


def test_evaluate_case_skips_optional_checks_without_expectations():
    expected = _expected(
        expected_strategies=[],
        expected_intents=[],
        expected_citation_file_hints=[],
        forbidden_brand_file_hints=[],
        expect_safety_warning_null=None,
        expect_ticket_draft=None,
    )
    actual = _actual(
        strategy="anything",
        intent="ANY_INTENT",
        citations=[],
        safety_warning="warning",
        suggested_action={"action": "create_ticket"},
    )

    result = evaluate_case(expected, actual)
    assert result["passed"] is True
    assert result["failed_checks"] == []


def test_build_report_computes_summary_latency_and_category_stats():
    cases = [
        {
            "case_id": "USIM-A",
            "category": "manual_usage_clean",
            "query": "q1",
            "expected_strategies": ["single_source"],
            "expected_intents": ["MANUAL_USAGE"],
            "expected_citation_file_hints": ["manual.pdf"],
            "forbidden_brand_file_hints": [],
            "expect_safety_warning_null": True,
            "expect_ticket_draft": None,
        },
        {
            "case_id": "USIM-B",
            "category": "error_code_fake_or_cross_brand",
            "query": "q2",
            "expected_strategies": [],
            "expected_intents": [],
            "expected_citation_file_hints": [],
            "forbidden_brand_file_hints": ["LG"],
            "expect_safety_warning_null": False,
            "expect_ticket_draft": False,
        },
        {
            "case_id": "USIM-C",
            "category": "multi_source_comparison",
            "query": "q3",
            "expected_strategies": ["multi_source"],
            "expected_intents": ["COMPARISON"],
            "expected_citation_file_hints": ["a.pdf", "b.pdf"],
            "forbidden_brand_file_hints": [],
            "expect_safety_warning_null": True,
            "expect_ticket_draft": True,
        },
    ]
    results = [
        {
            "case_id": "USIM-A",
            "category": "manual_usage_clean",
            "query": "q1",
            "passed": True,
            "failed_checks": [],
            "latency_ms": 10.0,
            "actual_summary": {"retrieval_errors": {}},
        },
        {
            "case_id": "USIM-B",
            "category": "error_code_fake_or_cross_brand",
            "query": "q2",
            "passed": False,
            "failed_checks": [
                "retrieval_match",
                "status_match",
                "forbidden_leak",
                "ticket_ok",
                "retrieval_errors",
            ],
            "latency_ms": 20.0,
            "actual_summary": {"retrieval_errors": {"Q1": "timeout"}},
        },
        {
            "case_id": "USIM-C",
            "category": "multi_source_comparison",
            "query": "q3",
            "passed": True,
            "failed_checks": [],
            "latency_ms": 30.0,
            "actual_summary": {"retrieval_errors": {}},
        },
    ]

    report = build_report(cases, results, {"documents": 13, "brands": 3, "models": 8})

    assert report["dataset"] == "tests/eval/phase3_user_sim_100.jsonl"
    assert report["embedding_mode"] == "default"
    assert report["catalog_inventory"] == {"documents": 13, "brands": 3, "models": 8}
    assert report["summary"]["overall_pass_count"] == 2
    assert report["summary"]["overall_pass_rate"] == 0.6667
    assert report["summary"]["retrieval_accuracy"] == 0.6667
    assert report["summary"]["strategy_accuracy"] == 1.0
    assert report["summary"]["intent_accuracy"] == 1.0
    assert report["summary"]["status_accuracy"] == 0.6667
    assert report["summary"]["citation_hit_rate"] == 1.0
    assert report["summary"]["forbidden_brand_leak_count"] == 1
    assert report["summary"]["forbidden_brand_leak_rate"] == 0.3333
    assert report["summary"]["anti_hallucination_block_rate"] == 0.0
    assert report["summary"]["multi_source_completeness_rate"] == 1.0
    assert report["summary"]["safety_warning_clean_rate"] == 1.0
    assert report["summary"]["ticket_contract_pass_rate"] == 0.5
    assert report["summary"]["schema_valid_rate"] == 1.0
    assert report["summary"]["retrieval_error_count"] == 1
    assert report["latency_ms"] == {
        "p50": 20.0,
        "p95": 29.0,
        "max": 30.0,
        "mean": 20.0,
    }
    assert report["by_category"]["manual_usage_clean"] == {
        "total": 1,
        "passed": 1,
        "pass_rate": 1.0,
        "forbidden_leaks": 0,
    }
    assert (
        report["by_category"]["error_code_fake_or_cross_brand"]["forbidden_leaks"] == 1
    )
    assert len(report["by_category"]) == 12
    assert [item["case_id"] for item in report["failed_cases"]] == ["USIM-B"]
    assert report["failed_cases"][0]["expected"] == cases[1]
    assert len(report["results"]) == 3


def test_load_cases_reads_all_100_usim_cases():
    cases = load_cases()

    assert len(cases) == 100
    assert cases[0]["case_id"] == "USIM-001"
    assert cases[-1]["case_id"] == "USIM-100"
