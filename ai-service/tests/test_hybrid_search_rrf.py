# File: ai-service/tests/test_hybrid_search_rrf.py
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.core.hybrid_search import (
    execute_hybrid_rrf_search,
    extract_structured_error_guidance,
)
from app.mcp.tools.lookup_error_code import (
    LookupErrorCodeInput,
    lookup_error_code,
)


@pytest.mark.anyio
async def test_extract_structured_error_guidance():
    chunks = [
        {
            "content": (
                "Mã lỗi E10 xuất hiện khi nguồn cấp nước vào máy bị yếu hoặc gián đoạn.\n"
                "Bước 1: Kiểm tra vòi cấp nước đã mở hoàn toàn chưa.\n"
                "Bước 2: Kiểm tra lưới lọc van cấp xem có bị cặn bẩn bám không.\n"
                "CẢNH BÁO AN TOÀN: Rút phích cắm điện trước khi tháo lắp đầu cấp nước."
            )
        }
    ]
    cause, steps, safety_notes = extract_structured_error_guidance("E10", chunks)
    assert "E10" in cause
    assert len(steps) >= 2
    assert any("vòi cấp nước" in s for s in steps)
    assert any("Rút phích cắm" in sn for sn in safety_notes)


@pytest.mark.anyio
async def test_execute_hybrid_rrf_search_with_mock_db():
    mock_db = MagicMock()
    mock_mappings = [
        {
            "id": "11111111-1111-1111-1111-111111111111",
            "document_id": "22222222-2222-2222-2222-222222222222",
            "chunk_index": 0,
            "content": "Hướng dẫn sử dụng máy giặt cửa ngang model T2310VBTN.",
            "metadata": {
                "file_name": "Manual_T2310VBTN.pdf",
                "page_number": 3,
                "section_title": "Cài đặt chương trình",
                "product_model": "T2310VBTN",
                "doc_type": "manual",
            },
            "vector_sim": 0.92,
            "fts_score": 2.1,
            "rrf_score": 0.0312,
        }
    ]

    mock_exec_res = MagicMock()
    mock_mappings_res = MagicMock()
    mock_mappings_res.all.return_value = mock_mappings
    mock_exec_res.mappings.return_value = mock_mappings_res
    mock_db.execute = AsyncMock(return_value=mock_exec_res)

    mock_emb = AsyncMock()
    mock_emb.embed.return_value = {"embedding": [[0.1] * 768]}

    results = await execute_hybrid_rrf_search(
        query_text="cách giặt nhanh",
        doc_type="manual",
        product_model="T2310VBTN",
        db=mock_db,
        embedding_service=mock_emb,
    )

    assert len(results) == 1
    assert results[0]["chunk_id"] == "11111111-1111-1111-1111-111111111111"
    assert results[0]["page_number"] == 3
    assert results[0]["file_name"] == "Manual_T2310VBTN.pdf"
    sql_text = str(mock_db.execute.await_args.args[0])
    assert "LEFT JOIN products source_product" in sql_text
    assert "source_product.model_code" in sql_text


@pytest.mark.anyio
async def test_hybrid_search_logs_filter_diagnostics(caplog):
    mock_db = MagicMock()
    mock_exec_res = MagicMock()
    mock_mappings_res = MagicMock()
    mock_mappings_res.all.return_value = [
        {
            "id": "11111111-1111-1111-1111-111111111111",
            "document_id": "22222222-2222-2222-2222-222222222222",
            "chunk_index": 0,
            "content": "Máy giặt không quay khi khởi động.",
            "metadata": {"file_name": "Manual_T2310VBTN.pdf"},
            "vector_sim": 0.61,
            "rrf_score": 0.02,
        }
    ]
    mock_exec_res.mappings.return_value = mock_mappings_res
    mock_db.execute = AsyncMock(return_value=mock_exec_res)
    mock_emb = AsyncMock()
    mock_emb.embed.return_value = {"embedding": [[0.1] * 768]}

    with caplog.at_level("INFO", logger="app.core.hybrid_search"):
        await execute_hybrid_rrf_search(
            query_text="máy giặt không quay khi khởi động",
            doc_type="manual",
            db=mock_db,
            embedding_service=mock_emb,
        )

    record = next(
        record
        for record in caplog.records
        if record.message == "Hybrid search candidate diagnostics"
    )
    assert record.sql_rows == 1
    assert record.discarded_low_similarity == 1


@pytest.mark.anyio
async def test_model_scoped_search_keeps_semantic_candidates_below_global_threshold():
    mock_db = MagicMock()
    mock_exec_res = MagicMock()
    mock_mappings_res = MagicMock()
    mock_mappings_res.all.return_value = [
        {
            "id": "11111111-1111-1111-1111-111111111111",
            "document_id": "22222222-2222-2222-2222-222222222222",
            "chunk_index": 0,
            "content": "Kiểm tra nắp máy giặt khi máy không quay.",
            "metadata": {
                "file_name": "Manual_T2310VBTN.pdf",
                "product_model": "T2310VBTN",
            },
            "vector_sim": 0.61,
            "rrf_score": 0.02,
        }
    ]
    mock_exec_res.mappings.return_value = mock_mappings_res
    mock_db.execute = AsyncMock(return_value=mock_exec_res)
    mock_emb = AsyncMock()
    mock_emb.embed.return_value = {"embedding": [[0.1] * 768]}

    results = await execute_hybrid_rrf_search(
        query_text="không quay khi bấm khởi động",
        doc_type="manual",
        product_model="T2310VBTN",
        db=mock_db,
        embedding_service=mock_emb,
    )

    assert len(results) == 1
    assert results[0]["file_name"] == "Manual_T2310VBTN.pdf"


@pytest.mark.anyio
async def test_brand_scoped_search_keeps_semantic_candidates_below_global_threshold():
    mock_db = MagicMock()
    mock_exec_res = MagicMock()
    mock_mappings_res = MagicMock()
    mock_mappings_res.all.return_value = [
        {
            "id": "11111111-1111-1111-1111-111111111111",
            "document_id": "22222222-2222-2222-2222-222222222222",
            "chunk_index": 0,
            "content": "Chế độ iAUTO-X giúp điều hòa Panasonic điều chỉnh hoạt động.",
            "metadata": {"file_name": "Panasonic_Aircon.pdf", "brand": "Panasonic"},
            "vector_sim": 0.51,
            "rrf_score": 0.02,
        }
    ]
    mock_exec_res.mappings.return_value = mock_mappings_res
    mock_db.execute = AsyncMock(return_value=mock_exec_res)
    mock_emb = AsyncMock()
    mock_emb.embed.return_value = {"embedding": [[0.1] * 768]}

    results = await execute_hybrid_rrf_search(
        query_text="iAUTO-X điều hòa Panasonic",
        doc_type="manual",
        brand="Panasonic",
        db=mock_db,
        embedding_service=mock_emb,
    )

    assert len(results) == 1
    assert results[0]["file_name"] == "Panasonic_Aircon.pdf"


@pytest.mark.anyio
async def test_hybrid_search_discards_low_relevance_rows():
    mock_db = MagicMock()
    mock_exec_res = MagicMock()
    mock_mappings_res = MagicMock()
    mock_mappings_res.all.return_value = [
        {
            "id": "11111111-1111-1111-1111-111111111111",
            "document_id": "22222222-2222-2222-2222-222222222222",
            "chunk_index": 0,
            "content": "Unrelated content",
            "metadata": {"file_name": "unrelated.pdf", "page_number": 1},
            "vector_sim": 0.64,
            "rrf_score": 0.02,
        }
    ]
    mock_exec_res.mappings.return_value = mock_mappings_res
    mock_db.execute = AsyncMock(return_value=mock_exec_res)
    mock_emb = AsyncMock()
    mock_emb.embed.return_value = {"embedding": [[0.1] * 768]}

    results = await execute_hybrid_rrf_search(
        query_text="warranty",
        db=mock_db,
        embedding_service=mock_emb,
    )

    assert results == []


@pytest.mark.anyio
async def test_mcp_tools_with_db_mock(monkeypatch):
    mock_results = [
        {
            "chunk_id": "11111111-1111-1111-1111-111111111111",
            "document_id": "22222222-2222-2222-2222-222222222222",
            "chunk_index": 0,
            "content": "Bảng mã lỗi OE: Ống xả nước bị nghẽn.\nBước 1: Kiểm tra ống xả.\nCảnh báo: Rút điện trước khi kiểm tra.",
            "metadata": {
                "file_name": "Manual_OE.pdf",
                "page_number": 15,
                "doc_type": "manual",
            },
            "file_name": "Manual_OE.pdf",
            "page_number": 15,
            "section_title": "Bảng mã lỗi",
            "similarity_score": 0.88,
            "rrf_score": 0.029,
        }
    ]

    async def _mock_rrf(*args, **kwargs):
        return mock_results

    import sys

    monkeypatch.setattr(
        sys.modules["app.mcp.tools.lookup_error_code"],
        "execute_hybrid_rrf_search",
        _mock_rrf,
    )
    res = await lookup_error_code(
        LookupErrorCodeInput(error_code="OE", product_model="T2310VBTN")
    )
    assert res.source.file_name == "Manual_OE.pdf"
    assert res.source.page_number == 15
    assert len(res.steps) >= 1
