from datetime import datetime, timezone

import pytest
from app.config import PipelineTuningSettings
from app.schemas.catalog import (
    CatalogOperationalCounts,
    DocumentCatalogEntry,
    DocumentCatalogSnapshot,
)
from app.services.document_catalog import DocumentCatalogCache
from app.services.entity_resolution.entity_resolver import resolve_entities
from app.services.orchestration.state import QueryState
from app.services.query_engine.entity_extractor import extract_entities
from app.services.query_engine.query_normalizer import normalize_query_text


async def _make_catalog() -> DocumentCatalogCache:
    cache = DocumentCatalogCache()
    entries = [
        DocumentCatalogEntry(
            document_id="doc-lg-1",
            file_name="Manual_LG_T2310VBTN.pdf",
            normalized_file_name="manual lg t2310vbtn",
            doc_type="manual",
            manufacturer="LG",
            brand="LG",
            product_model="T2310VBTN",
            category="washing_machine",
            total_chunks=10,
            indexed_chunks=10,
            status="completed",
            retrieval_ready=True,
        ),
        DocumentCatalogEntry(
            document_id="doc-pan-1",
            file_name="Manual_Panasonic_CU_CS_XU9BKH_8.pdf",
            normalized_file_name="manual panasonic cu cs xu9bkh 8",
            doc_type="manual",
            manufacturer="Panasonic",
            brand="Panasonic",
            product_model="CU/CS-XU9BKH-8",
            category="air_conditioner",
            total_chunks=12,
            indexed_chunks=12,
            status="completed",
            retrieval_ready=True,
        ),
        DocumentCatalogEntry(
            document_id="doc-ph-1",
            file_name="Manual_Philips_HD9252_90.pdf",
            normalized_file_name="manual philips hd9252 90",
            doc_type="manual",
            manufacturer="Philips",
            brand="Philips",
            product_model="HD9252/90",
            category="fryer",
            total_chunks=8,
            indexed_chunks=8,
            status="completed",
            retrieval_ready=True,
        ),
        DocumentCatalogEntry(
            document_id="doc-ph-2",
            file_name="Manual_Philips_HD9270_90.pdf",
            normalized_file_name="manual philips hd9270 90",
            doc_type="manual",
            manufacturer="Philips",
            brand="Philips",
            product_model="HD9270/90",
            category="fryer",
            total_chunks=8,
            indexed_chunks=8,
            status="completed",
            retrieval_ready=True,
        ),
    ]
    snapshot = DocumentCatalogSnapshot(
        version="txid:100",
        generated_at=datetime.now(timezone.utc),
        total_documents=len(entries),
        retrieval_ready_count=len(entries),
        operational_counts=CatalogOperationalCounts(pending=0, processing=0, failed=0),
        entries=entries,
    )
    await cache.accept(snapshot)
    return cache


@pytest.mark.anyio
async def test_subcode_resolves_panasonic_cs_to_cu_cs():
    cache = await _make_catalog()
    q = "Điều hòa Panasonic CS-XU9BKH-8 báo lỗi H11 là bị gì?"
    norm = normalize_query_text(q)
    ent = extract_entities(q, norm)
    state = QueryState(
        trace_id="t-pan",
        raw_query=q,
        normalized_query=norm,
        extracted_brands=ent.brands,
        extracted_models=ent.models,
        extracted_error_codes=ent.error_codes,
    )
    out = resolve_entities(state, cache, PipelineTuningSettings())
    models = [e for e in out["resolved_entities"] if e.entity_type == "product_model"]
    assert len(models) == 1
    assert models[0].canonical_value == "CU/CS-XU9BKH-8"
    assert models[0].match_type == "normalized_exact"
    assert models[0].is_confirmed is True
    assert out["requires_clarification"] is False


@pytest.mark.anyio
async def test_catalog_suffix_alias_resolves_short_model_code():
    cache = await _make_catalog()
    q = "dieu hoa pana xu9bkh bao loi H11"
    norm = normalize_query_text(q)
    ent = extract_entities(q, norm, catalog_index=cache.get_memory_index())
    assert "xu9bkh" in [model.casefold() for model in ent.models]
    state = QueryState(
        trace_id="t-pan-suffix",
        raw_query=q,
        normalized_query=norm,
        extracted_brands=ent.brands,
        extracted_models=ent.models,
        extracted_error_codes=ent.error_codes,
    )
    out = resolve_entities(state, cache, PipelineTuningSettings())
    models = [e for e in out["resolved_entities"] if e.entity_type == "product_model"]
    assert len(models) == 1
    assert models[0].canonical_value == "CU/CS-XU9BKH-8"
    assert models[0].is_confirmed is True


@pytest.mark.anyio
async def test_brand_aliases_and_fuzzy_vs_unknown_brand():
    cache = await _make_catalog()
    tuning = PipelineTuningSettings()
    for typo, expected in (
        ("philip", "Philips"),
        ("phillips", "Philips"),
        ("pana", "Panasonic"),
        ("panasonik", "Panasonic"),
    ):
        state = QueryState(
            trace_id=f"t-{typo}",
            raw_query=f"bảo hành {typo}",
            normalized_query=f"bảo hành {typo}",
            extracted_brands=[typo],
        )
        out = resolve_entities(state, cache, tuning)
        brand_item = out["resolved_entities"][0]
        assert brand_item.canonical_value == expected
        assert brand_item.is_confirmed is True

    samsung_state = QueryState(
        trace_id="t-samsung",
        raw_query="bảo hành Samsung",
        normalized_query="bảo hành Samsung",
        extracted_brands=["Samsung"],
    )
    samsung_out = resolve_entities(samsung_state, cache, tuning)
    assert samsung_out["resolved_entities"][0].is_confirmed is False
    assert samsung_out["resolved_entities"][0].canonical_value is None


@pytest.mark.anyio
async def test_model_fuzzy_never_auto_confirms_and_error_code_stays_exact():
    cache = await _make_catalog()
    tuning = PipelineTuningSettings()
    for partial, expected_subset in (
        ("HD925", {"HD9252/90"}),
        ("HD92", {"HD9252/90", "HD9270/90"}),
    ):
        state = QueryState(
            trace_id=f"t-{partial}",
            raw_query=f"hướng dẫn {partial}",
            normalized_query=f"hướng dẫn {partial}",
            extracted_models=[partial],
        )
        out = resolve_entities(state, cache, tuning)
        model_item = out["resolved_entities"][0]
        assert model_item.is_confirmed is False
        assert model_item.canonical_value is None
        assert expected_subset.issubset(set(model_item.candidates))
        assert out["requires_clarification"] is True

    oled = QueryState(
        trace_id="t-oled",
        raw_query="bảo hành Philips 55OLED818",
        normalized_query="bảo hành Philips 55OLED818",
        extracted_brands=["Philips"],
        extracted_models=["55OLED818"],
    )
    oled_out = resolve_entities(oled, cache, tuning)
    model_item = [
        e for e in oled_out["resolved_entities"] if e.entity_type == "product_model"
    ][0]
    assert model_item.match_type == "none"
    assert model_item.candidates == []
    assert oled_out["requires_clarification"] is True

    err = QueryState(
        trace_id="t-err",
        raw_query="lỗi E999 và F04",
        normalized_query="lỗi E999 và F04",
        extracted_error_codes=["E999", "F04"],
    )
    err_out = resolve_entities(err, cache, tuning)
    assert [e.canonical_value for e in err_out["resolved_entities"]] == ["E999", "F04"]
