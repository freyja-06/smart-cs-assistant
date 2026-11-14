# File: ai-service/tests/test_document_parser.py
from pathlib import Path
import pytest
from app.core.document_parser import (
    DocumentParseError,
    SurgicalDocumentParser,
    StructuredBlock,
)

FIXTURES_DIR = (
    Path(__file__).resolve().parent.parent.parent
    / "backend"
    / "src"
    / "modules"
    / "documents"
    / "__fixtures__"
)


def test_normalize_text():
    parser = SurgicalDocumentParser()
    raw = "Trường  hợp\r\n\r\n\r\nđặc  biệt \x00 máy giặt."
    norm = parser.normalize_text(raw)
    assert "\x00" not in norm
    assert "\r" not in norm
    assert "  " not in norm
    assert "Trường hợp\n\nđặc biệt máy giặt." in norm


def test_parse_pdf_fixture_two_pages():
    fixture = FIXTURES_DIR / "two-pages.pdf"
    if not fixture.exists():
        pytest.skip(f"Fixture {fixture} not found")
    parser = SurgicalDocumentParser()
    blocks = parser.parse(fixture, product_model="T2310VBTN")
    assert len(blocks) > 0
    pages = {b.page_number for b in blocks}
    assert 1 in pages or 2 in pages


def test_parse_docx_fixture():
    fixture = FIXTURES_DIR / "sample.docx"
    if not fixture.exists():
        pytest.skip(f"Fixture {fixture} not found")
    parser = SurgicalDocumentParser()
    blocks = parser.parse(fixture, product_model="T2310VBTN")
    assert len(blocks) > 0
    assert any(b.text for b in blocks)


def test_parse_scanned_pdf_raises_document_parse_error():
    fixture = FIXTURES_DIR / "scanned.pdf"
    if not fixture.exists():
        pytest.skip(f"Fixture {fixture} not found")
    parser = SurgicalDocumentParser()
    with pytest.raises(DocumentParseError, match="PDF appears to be a scanned image"):
        parser.parse(fixture)
