# File: ai-service/tests/test_chunking_engine.py
import uuid

from app.core.chunking_engine import (
    DocumentContext,
    StructureAwareParentChildChunker,
)
from app.core.document_parser import StructuredBlock


def test_chunker_generates_required_6_metadata_keys():
    ctx = DocumentContext(
        document_id=str(uuid.uuid4()),
        product_model="T2310VBTN",
        category="washing_machine",
        doc_type="manual",
        original_file_name="LG_Manual.pdf",
    )
    blocks = [
        StructuredBlock(
            page_number=1,
            block_type="heading",
            text="1. Giới thiệu tổng quan",
            heading_level=1,
        ),
        StructuredBlock(
            page_number=1,
            block_type="paragraph",
            text="Máy giặt LG T2310VBTN là dòng máy giặt cửa trên hiện đại.",
        ),
    ]
    chunker = StructureAwareParentChildChunker()
    chunks = chunker.build_chunks(blocks, ctx)
    assert len(chunks) >= 1
    meta = chunks[0].metadata
    # 6 khóa bắt buộc
    assert meta["product_model"] == "T2310VBTN"
    assert meta["category"] == "washing_machine"
    assert meta["doc_type"] == "manual"
    assert meta["page_number"] == 1
    assert meta["file_name"] == "LG_Manual.pdf"
    assert meta["section_title"] == "1. Giới thiệu tổng quan"


def test_chunker_contextual_header_contains_breadcrumbs():
    ctx = DocumentContext(
        document_id=str(uuid.uuid4()),
        product_model="T2310VBTN",
        category="washing_machine",
        doc_type="manual",
        original_file_name="LG_Manual.pdf",
    )
    blocks = [
        StructuredBlock(
            page_number=4,
            block_type="heading",
            text="4. Khắc phục sự cố",
            heading_level=1,
        ),
        StructuredBlock(
            page_number=4,
            block_type="heading",
            text="4.2. Bảng mã lỗi",
            heading_level=2,
        ),
        StructuredBlock(
            page_number=4,
            block_type="error_block",
            text="Lỗi IE: Không cấp nước. Kiểm tra vòi nước.",
            error_codes=["IE"],
        ),
    ]
    chunker = StructureAwareParentChildChunker()
    chunks = chunker.build_chunks(blocks, ctx)
    assert len(chunks) >= 1
    header = chunks[0].context_header
    assert "Thiết bị: T2310VBTN" in header
    assert "4. Khắc phục sự cố > 4.2. Bảng mã lỗi" in header
    assert "Trang: 4" in header


def test_split_markdown_table_repeats_header():
    chunker = StructureAwareParentChildChunker()
    md_table = "| Thông số | Giá trị |\n| --- | --- |\n" + "\n".join(
        f"| Thông số {i} | Giá trị {i} |" for i in range(30)
    )
    sub_chunks = chunker._split_markdown_table(md_table, max_chars=400)
    assert len(sub_chunks) > 1
    for sub in sub_chunks:
        assert sub.startswith("| Thông số | Giá trị |\n| --- | --- |")


def test_chunk_indices_are_unique_and_monotonic():
    ctx = DocumentContext(
        document_id=str(uuid.uuid4()),
        product_model="T2310VBTN",
        category="washing_machine",
        doc_type="manual",
        original_file_name="LG_Manual.pdf",
    )
    blocks = [
        StructuredBlock(
            page_number=1, block_type="heading", text="1. Header", heading_level=1
        ),
        StructuredBlock(page_number=1, block_type="paragraph", text="Long text " * 150),
        StructuredBlock(page_number=1, block_type="paragraph", text="More text " * 150),
    ]
    chunker = StructureAwareParentChildChunker()
    chunks = chunker.build_chunks(blocks, ctx)
    assert len(chunks) > 1
    indices = [c.chunk_index for c in chunks]
    assert indices == list(range(len(chunks)))
