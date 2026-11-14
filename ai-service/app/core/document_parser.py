from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import docx
import fitz  # PyMuPDF
import pdfplumber

MIN_CHARS_PER_PAGE = 20

SECTION_KEYWORDS = (
    "thông số kỹ thuật",
    "specifications",
    "hướng dẫn lắp đặt",
    "hướng dẫn sử dụng",
    "bảng mã lỗi",
    "mã lỗi",
    "khắc phục sự cố",
    "error codes",
    "troubleshooting",
    "cảnh báo an toàn",
    "điều khoản bảo hành",
    "chính sách bảo hành",
    "bảo hành",
    "chính sách đổi trả",
    "điều kiện đổi trả",
    "đổi trả",
    "trường hợp từ chối",
    "warranty policy",
    "bảo trì",
    "vệ sinh",
    "câu hỏi thường gặp",
    "faq",
)

CALLOUT_PREFIXES = (
    "cảnh báo",
    "lưu ý",
    "thận trọng",
    "chú ý",
    "warning",
    "caution",
    "note",
    "notice",
)

RE_ERROR_CODE_LINE = re.compile(
    r"^(?:(?:Mã\s+lỗi|Lỗi|Error(?:\s+Code)?|Code)\s*[:\-]?\s*)?([A-Z]{1,3}\d{0,3}|[EHUdF]\d{1,3})\s*(?:[:–\-]|\s{2,})",
    re.IGNORECASE,
)
RE_NUMBERED_HEADING = re.compile(
    r"^(?:(?:Chương|Phần|Mục|Điều|Khoản|Chapter|Section|Part)\s+\d+|"
    r"[IVXLCDM]+\.|"
    r"\d+(?:\.\d+){0,3}[\.\)])\s+\S+",
    re.IGNORECASE,
)
RE_TOC_LINE = re.compile(r"\.{3,}\s*\d+\s*$")


class DocumentParseError(Exception):
    """Ngoại lệ khi tài liệu rỗng hoặc là bản scan không có lớp văn bản."""


@dataclass
class StructuredBlock:
    page_number: int
    block_type: (
        str  # 'heading', 'paragraph', 'table', 'list_item', 'callout', 'error_block'
    )
    text: str
    heading_level: int = 0
    error_codes: list[str] = field(default_factory=list)


class SurgicalDocumentParser:
    """
    Trình phân tích tài liệu lai:
    - PDF: PyMuPDF tốc độ cao cho văn bản & font-size heading + pdfplumber chỉ cho trang có bảng.
    - DOCX: Duyệt cây XML python-docx để giữ thứ tự đoạn văn, Heading 1-3, bảng biểu và ngắt trang.
    """

    @staticmethod
    def normalize_text(raw: str) -> str:
        if not raw:
            return ""
        text = unicodedata.normalize("NFC", raw.replace("\x00", ""))
        text = re.sub(r"\r\n|\r", "\n", text)
        lines = [re.sub(r"[^\S\n]+", " ", line).strip() for line in text.split("\n")]
        text = "\n".join(lines)
        return re.sub(r"\n{3,}", "\n\n", text).strip()

    def parse(
        self, file_path: Path, product_model: str | None = None
    ) -> list[StructuredBlock]:
        ext = file_path.suffix.lower()
        if ext == ".pdf":
            return self._parse_pdf(file_path, product_model)
        if ext == ".docx":
            return self._parse_docx(file_path, product_model)
        raise DocumentParseError(f"Unsupported file format: {ext}")

    def _extract_page_lines(
        self, page: fitz.Page
    ) -> tuple[bool, bool, list[tuple[str, float, bool]], list[float]]:
        plain = self.normalize_text(page.get_text("text") or "")
        has_text = len(re.sub(r"\s+", "", plain)) >= MIN_CHARS_PER_PAGE
        has_table = False
        try:
            tabs = page.find_tables()
            if tabs and len(tabs.tables) > 0:
                has_table = True
        except Exception:
            pass

        page_dict = page.get_text("dict")
        lines_with_style: list[tuple[str, float, bool]] = []
        font_sizes: list[float] = []
        for block in page_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                if not spans:
                    continue
                line_text = self.normalize_text(
                    "".join(s.get("text", "") for s in spans)
                )
                if not line_text or RE_TOC_LINE.search(line_text):
                    continue
                max_size = max(float(s.get("size", 11.0)) for s in spans)
                is_bold = any(bool(int(s.get("flags", 0)) & 16) for s in spans)
                font_sizes.append(max_size)
                lines_with_style.append((line_text, max_size, is_bold))
        return has_text, has_table, lines_with_style, font_sizes

    def _extract_pdf_tables(
        self, file_path: Path, table_pages: set[int], product_model: str | None
    ) -> dict[int, list[str]]:
        if not table_pages:
            return {}
        extracted: dict[int, list[str]] = {}
        with pdfplumber.open(str(file_path)) as plumber_pdf:
            for p_num in sorted(table_pages):
                p_obj = plumber_pdf.pages[p_num - 1]
                raw_tables = p_obj.extract_tables() or []
                md_tables = [
                    self._serialize_table(tbl, product_model)
                    for tbl in raw_tables
                    if tbl and len(tbl) >= 2
                ]
                extracted[p_num] = [t for t in md_tables if t]
                p_obj.flush_cache()
        return extracted

    def _parse_pdf(
        self, file_path: Path, product_model: str | None
    ) -> list[StructuredBlock]:
        doc = fitz.open(str(file_path))
        if len(doc) == 0:
            doc.close()
            raise DocumentParseError(
                "PDF appears to be a scanned image without selectable text"
            )

        raw_pages_lines: list[tuple[int, list[tuple[str, float, bool]]]] = []
        table_page_numbers: set[int] = set()
        all_font_sizes: list[float] = []
        has_valid_text = False

        for page_idx in range(len(doc)):
            page_num = page_idx + 1
            has_txt, has_tbl, lines, f_sizes = self._extract_page_lines(doc[page_idx])
            if has_txt:
                has_valid_text = True
            if has_tbl:
                table_page_numbers.add(page_num)
            all_font_sizes.extend(f_sizes)
            raw_pages_lines.append((page_num, lines))

        doc.close()
        if not has_valid_text:
            raise DocumentParseError(
                "PDF appears to be a scanned image without selectable text"
            )

        base_font_size = (
            sorted(all_font_sizes)[len(all_font_sizes) // 2] if all_font_sizes else 11.0
        )
        running_headers = self._detect_running_headers(raw_pages_lines)
        extracted_tables = self._extract_pdf_tables(
            file_path, table_page_numbers, product_model
        )

        blocks: list[StructuredBlock] = []
        for page_num, styled_lines in raw_pages_lines:
            for line_text, f_size, is_bold in styled_lines:
                norm_header_key = re.sub(r"\d+", "#", line_text.lower()).strip()
                if norm_header_key not in running_headers:
                    blocks.append(
                        self._classify_line(
                            page_num, line_text, f_size, is_bold, base_font_size
                        )
                    )

            for md_table in extracted_tables.get(page_num, []):
                blocks.append(
                    StructuredBlock(
                        page_number=page_num, block_type="table", text=md_table
                    )
                )

        return blocks

    def _parse_docx(
        self, file_path: Path, product_model: str | None
    ) -> list[StructuredBlock]:
        doc = docx.Document(str(file_path))
        blocks: list[StructuredBlock] = []
        current_page = 1

        # Duyệt tuần tự cả đoạn văn (w:p) và bảng (w:tbl) theo đúng thứ tự trong XML body
        for child in doc.element.body.iterchildren():
            tag = child.tag.split("}")[-1]
            if tag == "p":
                if child.findall(
                    ".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}lastRenderedPageBreak"
                ) or child.findall(
                    ".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}br[@{http://schemas.openxmlformats.org/wordprocessingml/2006/main}type='page']"
                ):
                    current_page += 1

                para = docx.text.paragraph.Paragraph(child, doc)
                text = self.normalize_text(para.text)
                if not text or RE_TOC_LINE.search(text):
                    continue

                style_name = (para.style.name or "").lower() if para.style else ""
                if style_name.startswith("heading"):
                    lvl_match = re.search(r"\d+", style_name)
                    lvl = min(int(lvl_match.group(0)), 3) if lvl_match else 2
                    blocks.append(
                        StructuredBlock(
                            page_number=current_page,
                            block_type="heading",
                            text=text,
                            heading_level=lvl,
                        )
                    )
                else:
                    is_bold = any(bool(r.bold) for r in para.runs if r.text.strip())
                    blocks.append(
                        self._classify_line(current_page, text, 11.0, is_bold, 11.0)
                    )

            elif tag == "tbl":
                table = docx.table.Table(child, doc)
                grid: list[list[str | None]] = []
                for row in table.rows:
                    grid.append([self.normalize_text(cell.text) for cell in row.cells])
                md_table = self._serialize_table(grid, product_model)
                if md_table:
                    blocks.append(
                        StructuredBlock(
                            page_number=current_page,
                            block_type="table",
                            text=md_table,
                        )
                    )

        if not blocks:
            raise DocumentParseError("Document contains no text")
        return blocks

    def _detect_running_headers(
        self, raw_pages_lines: list[tuple[int, list[tuple[str, float, bool]]]]
    ) -> set[str]:
        total_pages = len(raw_pages_lines)
        if total_pages < 3:
            return set()
        threshold = max(3, int(total_pages * 0.3))
        counts: dict[str, int] = {}
        for _, lines in raw_pages_lines:
            if not lines:
                continue
            candidates = lines[:2] + lines[-2:]
            seen_on_page: set[str] = set()
            for text, _, _ in candidates:
                key = re.sub(r"\d+", "#", text.lower()).strip()
                if 3 <= len(key) <= 90:
                    seen_on_page.add(key)
            for key in seen_on_page:
                counts[key] = counts.get(key, 0) + 1
        return {k for k, v in counts.items() if v >= threshold}

    def _classify_line(
        self,
        page_num: int,
        text: str,
        f_size: float,
        is_bold: bool,
        base_size: float,
    ) -> StructuredBlock:
        lower = text.lower()
        if any(lower.startswith(prefix) for prefix in CALLOUT_PREFIXES):
            return StructuredBlock(
                page_number=page_num, block_type="callout", text=text
            )

        err_match = RE_ERROR_CODE_LINE.match(text)
        if err_match and len(text) <= 200:
            code = err_match.group(1).upper()
            return StructuredBlock(
                page_number=page_num,
                block_type="error_block",
                text=text,
                error_codes=[code],
            )

        is_short_line = len(text) <= 110 and not text.endswith((".", ":", ";", ","))
        has_sec_kw = any(kw in lower for kw in SECTION_KEYWORDS)
        is_numbered = bool(RE_NUMBERED_HEADING.match(text))

        if is_short_line and (
            f_size >= base_size + 1.8
            or (is_bold and (has_sec_kw or is_numbered))
            or (text.isupper() and len(text.split()) >= 2 and has_sec_kw)
        ):
            level = 1 if f_size >= base_size + 3.0 else (2 if is_numbered else 3)
            return StructuredBlock(
                page_number=page_num,
                block_type="heading",
                text=text,
                heading_level=level,
            )

        return StructuredBlock(page_number=page_num, block_type="paragraph", text=text)

    def _serialize_table(
        self, raw_table: list[list[str | None]], product_model: str | None
    ) -> str:
        cleaned_rows: list[list[str]] = []
        for row in raw_table:
            cells = [
                self.normalize_text(c or "").replace("\n", " ").replace("|", "\\|")
                for c in row
            ]
            if any(cells):
                cleaned_rows.append(cells)
        if len(cleaned_rows) < 2:
            return ""

        headers = cleaned_rows[0]
        md_lines = [
            "| " + " | ".join(headers) + " |",
            "| " + " | ".join(["---"] * len(headers)) + " |",
        ]
        model_prefix = f"[Model: {product_model}] " if product_model else ""
        for row in cleaned_rows[1:]:
            padded = row + [""] * max(0, len(headers) - len(row))
            kv_pairs = [
                f"{headers[i]}: {padded[i]}" if headers[i] else padded[i]
                for i in range(len(headers))
                if padded[i]
            ]
            row_str = "| " + " | ".join(padded[: len(headers)]) + " |"
            if kv_pairs:
                row_str += f" ({model_prefix}{'; '.join(kv_pairs)})"
            md_lines.append(row_str)
        return "\n".join(md_lines)
