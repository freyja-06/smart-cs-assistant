from app.services.query_engine.entity_extractor import extract_entities


def test_explicit_error_keywords_extract_numeric_leading_e_codes():
    entities = extract_entities("mã lỗi 1E, 4E và 5E", "mã lỗi 1E, 4E và 5E")

    assert entities.error_codes == ["1E", "4E", "5E"]


def test_explicit_error_keywords_do_not_extract_numeric_leading_units():
    entities = extract_entities(
        "mã lỗi 2V 5A 10W 24H 2L 5G 15KG 220V 50HZ",
        "mã lỗi 2V 5A 10W 24H 2L 5G 15KG 220V 50HZ",
    )

    assert entities.error_codes == []
