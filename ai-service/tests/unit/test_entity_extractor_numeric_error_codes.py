import pytest
from app.services.orchestration.state import IntentType
from app.services.query_engine.entity_extractor import extract_entities
from app.services.query_engine.intent_classifier import classify_intent
from app.services.query_engine.query_normalizer import normalize_query_text


def test_explicit_error_keywords_extract_numeric_leading_e_codes():
    entities = extract_entities("mã lỗi 1E, 4E và 5E", "mã lỗi 1E, 4E và 5E")

    assert entities.error_codes == ["1E", "4E", "5E"]


def test_explicit_error_keywords_do_not_extract_numeric_leading_units():
    entities = extract_entities(
        "mã lỗi 2V 5A 10W 24H 2L 5G 15KG 220V 50HZ",
        "mã lỗi 2V 5A 10W 24H 2L 5G 15KG 220V 50HZ",
    )

    assert entities.error_codes == []


@pytest.mark.parametrize(
    "query, expected_errors, expected_models",
    [
        (
            "Trên máy giặt LG T2310VBTN lỗi IE vs OE khác nhau chỗ nào?",
            ["IE", "OE"],
            ["T2310VBTN"],
        ),
        (
            "Máy giặt LG T2310VBTN báo lỗi IE và lỗi E999 nghĩa là gì?",
            ["IE", "E999"],
            ["T2310VBTN"],
        ),
        (
            "Điều hòa CS-XU9BKH-8 báo mã H11 với mã lỗi H21 là sao?",
            ["H11", "H21"],
            ["CS-XU9BKH-8"],
        ),
        (
            "Điều hòa CS-XU9BKH-8 báo mã H11 với H21 là sao?",
            ["H11", "H21"],
            ["CS-XU9BKH-8"],
        ),
        (
            "Máy giặt LG T2310VBTN lỗi IE so với OE khác gì?",
            ["IE", "OE"],
            ["T2310VBTN"],
        ),
    ],
)
def test_multi_error_connectors_and_repeated_error_nouns(
    query: str, expected_errors: list[str], expected_models: list[str]
):
    norm = normalize_query_text(query)
    entities = extract_entities(query, norm)

    assert entities.error_codes == expected_errors
    assert entities.models == expected_models


def test_error_vs_error_on_single_model_demotes_comparison_intent():
    query = "Trên máy giặt LG T2310VBTN lỗi IE vs OE khác nhau chỗ nào?"
    norm = normalize_query_text(query)
    entities = extract_entities(query, norm)
    classified = classify_intent(norm, entities)

    assert classified.intent is IntentType.ERROR_CODE_LOOKUP
    assert IntentType.COMPARISON not in classified.secondary_intents


def test_standalone_lowercase_vs_error_code_still_extracted():
    query = "Điều hòa báo lỗi vs là gì?"
    norm = normalize_query_text(query)
    entities = extract_entities(query, norm)

    assert entities.error_codes == ["vs"]
