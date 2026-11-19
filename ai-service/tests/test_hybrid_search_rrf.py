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
