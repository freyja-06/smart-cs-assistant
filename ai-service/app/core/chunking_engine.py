from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass
from typing import Any

from app.core.document_parser import StructuredBlock

DEFAULT_SECTION_TITLE = "General"

# Cấu hình kích thước theo loại tài liệu (quy đổi ra số ký tự tiếng Việt chuẩn NFC)
DOC_TYPE_CHUNK_CONFIG: dict[str, dict[str, int]] = {
    "manual": {
        "target_child": 900,
        "max_child": 1350,
        "overlap": 120,
        "max_parent": 2700,
    },
    "troubleshooting": {
        "target_child": 800,
        "max_child": 1250,
        "overlap": 90,
        "max_parent": 2300,
    },
    "error_code": {
        "target_child": 580,
        "max_child": 1000,
        "overlap": 0,
        "max_parent": 2800,
    },
    "warranty_policy": {
        "target_child": 850,
        "max_child": 1350,
        "overlap": 140,
        "max_parent": 3000,
    },
    "return_policy": {
        "target_child": 800,
        "max_child": 1250,
        "overlap": 120,
        "max_parent": 2800,
    },
    "specifications": {
        "target_child": 650,
        "max_child": 1080,
        "overlap": 0,
        "max_parent": 2500,
    },
}

RE_CONDITIONAL_MARKER = re.compile(
    r"\b(?:với điều kiện|điều kiện áp dụng|ngoại trừ|trừ trường hợp|không áp dụng|"
    r"không được bảo hành|từ chối bảo hành|trong vòng\s+\d+\s*(?:ngày|tháng|năm)|"
    r"provided that|except when|exclusions?)\b",
    re.IGNORECASE,
)


@dataclass
class DocumentContext:
    document_id: str
    product_model: str | None
    category: str | None
    doc_type: str
    original_file_name: str


@dataclass
class ChunkRecordDTO:
    id: uuid.UUID
    document_id: uuid.UUID
    parent_chunk_id: uuid.UUID | None
    chunk_index: int
    chunk_type: str  # 'parent', 'child', 'standalone'
    is_searchable: bool
    content: str
    context_header: str
    content_hash: str
    metadata: dict[str, Any]

    @property
    def embedding_input(self) -> str:
        if self.context_header:
            return f"{self.context_header}\n{self.content}"
        return self.content


class StructureAwareParentChildChunker:
    """
    Động cơ phân mảnh phân cấp:
    - Tạo Parent Chunks theo Section/Clause.
    - Tạo Child Chunks có bảo vệ biên mã lỗi, bảng biểu, cảnh báo và điều kiện chính sách.
    - Tự động gắn Rule-Based Contextual Header vào từng Child Chunk.
    - Đảm bảo 100% đủ 6 khóa metadata bắt buộc ở cấp cao nhất của dict metadata.
    """

    def build_chunks(
        self, blocks: list[StructuredBlock], ctx: DocumentContext
    ) -> list[ChunkRecordDTO]:
        doc_uuid = uuid.UUID(str(ctx.document_id))
        cfg = DOC_TYPE_CHUNK_CONFIG.get(
            ctx.doc_type.lower(), DOC_TYPE_CHUNK_CONFIG["manual"]
        )

        sections = self._group_blocks_into_sections(blocks, cfg["max_parent"])
        all_records: list[ChunkRecordDTO] = []
        parent_idx = 0
        child_idx = 0

        for sec in sections:
            parent_text = "\n\n".join(b.text for b in sec["blocks"]).strip()
            if not parent_text:
                continue

            sec_path: list[str] = sec["section_path"]
            sec_title = sec_path[-1] if sec_path else DEFAULT_SECTION_TITLE
            page_start = sec["page_start"]
            page_end = sec["page_end"]
            error_codes = sorted(
                {code for b in sec["blocks"] for code in b.error_codes}
            )
            has_conditions = bool(RE_CONDITIONAL_MARKER.search(parent_text))
            has_warning = any(b.block_type == "callout" for b in sec["blocks"])

            header = self._build_contextual_header(ctx, sec_path, page_start)
            child_segments = self._split_section_into_children(sec["blocks"], cfg)

            # Nếu mục ngắn chỉ có 1 đoạn con: Tạo 1 bản ghi 'standalone' duy nhất
            if len(child_segments) <= 1:
                if not child_segments:
                    c_text = parent_text
                    c_page = page_start
                    c_type = "prose"
                    c_errs = error_codes
                else:
                    c_text, c_page, c_type, c_errs = child_segments[0]
                c_hash = hashlib.sha256(
                    f"{header}\n{c_text}".encode("utf-8")
                ).hexdigest()
                all_records.append(
                    ChunkRecordDTO(
                        id=uuid.uuid4(),
                        document_id=doc_uuid,
                        parent_chunk_id=None,
                        chunk_index=child_idx,
                        chunk_type="standalone",
                        is_searchable=True,
                        content=c_text,
                        context_header=header,
                        content_hash=c_hash,
                        metadata=self._build_metadata(
                            ctx=ctx,
                            page_number=c_page,
                            section_title=sec_title,
                            section_path=sec_path,
                            chunk_type="standalone",
                            content_type=c_type,
                            page_start=page_start,
                            page_end=page_end,
                            error_codes=c_errs or error_codes,
                            has_conditions=has_conditions,
                            has_warning=has_warning,
                            content_hash=c_hash,
                        ),
                    )
                )
                child_idx += 1
                continue

            # Nếu mục dài (> 1 đoạn con): Tạo 1 Parent Chunk + N Child Chunks
            parent_id = uuid.uuid4()
            p_hash = hashlib.sha256(parent_text.encode("utf-8")).hexdigest()
            all_records.append(
                ChunkRecordDTO(
                    id=parent_id,
                    document_id=doc_uuid,
                    parent_chunk_id=None,
                    chunk_index=parent_idx,
                    chunk_type="parent",
                    is_searchable=False,
                    content=parent_text,
                    context_header=header,
                    content_hash=p_hash,
                    metadata=self._build_metadata(
                        ctx=ctx,
                        page_number=page_start,
                        section_title=sec_title,
                        section_path=sec_path,
                        chunk_type="parent",
                        content_type="section_parent",
                        page_start=page_start,
                        page_end=page_end,
                        error_codes=error_codes,
                        has_conditions=has_conditions,
                        has_warning=has_warning,
                        content_hash=p_hash,
                    ),
                )
            )
            parent_idx += 1

            for c_text, c_page, c_type, c_errs in child_segments:
                c_header = self._build_contextual_header(ctx, sec_path, c_page)
                c_hash = hashlib.sha256(
                    f"{c_header}\n{c_text}".encode("utf-8")
                ).hexdigest()
                all_records.append(
                    ChunkRecordDTO(
                        id=uuid.uuid4(),
                        document_id=doc_uuid,
                        parent_chunk_id=parent_id,
                        chunk_index=child_idx,
                        chunk_type="child",
                        is_searchable=True,
                        content=c_text,
                        context_header=c_header,
                        content_hash=c_hash,
                        metadata=self._build_metadata(
                            ctx=ctx,
                            page_number=c_page,
                            section_title=sec_title,
                            section_path=sec_path,
                            chunk_type="child",
                            content_type=c_type,
                            page_start=page_start,
                            page_end=page_end,
                            error_codes=c_errs or error_codes,
                            has_conditions=bool(RE_CONDITIONAL_MARKER.search(c_text))
                            or has_conditions,
                            has_warning=has_warning,
                            content_hash=c_hash,
                            parent_chunk_id=str(parent_id),
                        ),
                    )
                )
                child_idx += 1

        return all_records

    def _group_blocks_into_sections(
        self, blocks: list[StructuredBlock], max_parent_chars: int
    ) -> list[dict[str, Any]]:
        sections: list[dict[str, Any]] = []
        heading_stack: dict[int, str] = {}
        current_blocks: list[StructuredBlock] = []
        current_chars = 0

        def flush_section() -> None:
            nonlocal current_blocks, current_chars
            if not current_blocks:
                return
            path = [heading_stack[k] for k in sorted(heading_stack.keys())]
            sections.append(
                {
                    "section_path": path if path else [DEFAULT_SECTION_TITLE],
                    "blocks": current_blocks,
                    "page_start": current_blocks[0].page_number,
                    "page_end": current_blocks[-1].page_number,
                }
            )
            current_blocks = []
            current_chars = 0

        for blk in blocks:
            if blk.block_type == "heading":
                flush_section()
                lvl = max(1, min(blk.heading_level, 3))
                heading_stack[lvl] = blk.text
                for deeper in [k for k in heading_stack if k > lvl]:
                    del heading_stack[deeper]
                continue

            # Không cắt rời callout hoặc mệnh đề điều kiện sang Parent khác
            is_locked_continuation = blk.block_type == "callout" or bool(
                RE_CONDITIONAL_MARKER.search(blk.text)
            )
            if (
                current_chars + len(blk.text) > max_parent_chars
                and current_blocks
                and not is_locked_continuation
            ):
                flush_section()

            current_blocks.append(blk)
            current_chars += len(blk.text) + 2

        flush_section()
        return sections

    def _flush_buffer_to_results(
        self,
        buf_texts: list[str],
        buf_page: int,
        buf_type: str,
        buf_errs: list[str],
        max_child: int,
        overlap: int,
        results: list[tuple[str, int, str, list[str]]],
    ) -> None:
        if not buf_texts:
            return
        joined = "\n\n".join(buf_texts).strip()
        err_list = list(set(buf_errs))
        if len(joined) <= max_child:
            results.append((joined, buf_page, buf_type, err_list))
        else:
            for sub in self._window_split_text(joined, max_child, overlap):
                results.append((sub, buf_page, buf_type, err_list))

    def _split_section_into_children(
        self, blocks: list[StructuredBlock], cfg: dict[str, int]
    ) -> list[tuple[str, int, str, list[str]]]:
        max_child = cfg["max_child"]
        overlap = cfg["overlap"]
        results: list[tuple[str, int, str, list[str]]] = []

        buf_texts: list[str] = []
        buf_page = blocks[0].page_number if blocks else 1
        buf_type = "prose"
        buf_errs: list[str] = []

        def flush() -> None:
            nonlocal buf_texts, buf_errs, buf_type
            self._flush_buffer_to_results(
                buf_texts, buf_page, buf_type, buf_errs, max_child, overlap, results
            )
            buf_texts = []
            buf_errs = []
            buf_type = "prose"

        for blk in blocks:
            if blk.block_type == "table":
                flush()
                for tbl in self._split_markdown_table(blk.text, max_child):
                    results.append((tbl, blk.page_number, "spec_table", []))
                continue

            if blk.block_type == "error_block" and buf_texts:
                flush()

            curr_len = sum(len(t) for t in buf_texts) + len(blk.text)
            is_locked = blk.block_type == "callout" or bool(
                RE_CONDITIONAL_MARKER.search(blk.text)
            )
            if curr_len > max_child and buf_texts and not is_locked:
                flush()

            if not buf_texts:
                buf_page = blk.page_number
                buf_type = (
                    "error_code_block" if blk.block_type == "error_block" else "prose"
                )

            buf_texts.append(blk.text)
            buf_errs.extend(blk.error_codes)

        flush()
        return results

    def _split_markdown_table(self, md_table: str, max_chars: int) -> list[str]:
        lines = md_table.strip().split("\n")
        if len(lines) <= 2 or len(md_table) <= max_chars:
            return [md_table]
        header_block = "\n".join(lines[:2])
        chunks: list[str] = []
        current_rows: list[str] = [header_block]
        current_len = len(header_block)

        for row in lines[2:]:
            if current_len + len(row) + 1 > max_chars and len(current_rows) > 1:
                chunks.append("\n".join(current_rows))
                current_rows = [header_block, row]
                current_len = len(header_block) + len(row) + 1
            else:
                current_rows.append(row)
                current_len += len(row) + 1
        if len(current_rows) > 1:
            chunks.append("\n".join(current_rows))
        return chunks

    def _window_split_text(self, text: str, max_chars: int, overlap: int) -> list[str]:
        if len(text) <= max_chars:
            return [text]
        parts: list[str] = []
        start = 0
        text_len = len(text)
        while start < text_len:
            end = min(start + max_chars, text_len)
            if end < text_len:
                window = text[max(start, end - 300) : end]
                for sep in ("\n\n", "\n", ". ", "; ", " "):
                    pos = window.rfind(sep)
                    if pos != -1:
                        end = max(start, end - 300) + pos + len(sep)
                        break
            parts.append(text[start:end].strip())
            if end >= text_len:
                break
            start = max(start + 1, end - overlap) if overlap > 0 else end
        return [p for p in parts if p]

    @staticmethod
    def _build_contextual_header(
        ctx: DocumentContext, section_path: list[str], page_number: int
    ) -> str:
        model_str = ctx.product_model or "General_Policy"
        cat_str = (ctx.category or "general").lower()
        doc_str = ctx.doc_type.lower()
        path_str = " > ".join(section_path) if section_path else DEFAULT_SECTION_TITLE
        return (
            f"[Thiết bị: {model_str} ({cat_str}) | Loại: {doc_str} | "
            f"Tài liệu: {ctx.original_file_name} | Mục: {path_str} | Trang: {page_number}]"
        )

    @staticmethod
    def _build_metadata(
        ctx: DocumentContext,
        page_number: int,
        section_title: str,
        section_path: list[str],
        chunk_type: str,
        content_type: str,
        page_start: int,
        page_end: int,
        error_codes: list[str],
        has_conditions: bool,
        has_warning: bool,
        content_hash: str,
        parent_chunk_id: str | None = None,
    ) -> dict[str, Any]:
        return {
            # 6 khóa bắt buộc giữ nguyên định dạng cho 4 MCP Tools & Citation UI
            "product_model": ctx.product_model,
            "category": ctx.category.lower() if ctx.category else None,
            "doc_type": ctx.doc_type.lower(),
            "page_number": int(page_number),
            "file_name": ctx.original_file_name,
            "section_title": section_title,
            # Các khóa mở rộng phục vụ Parent-Child, Filtering và Re-ingestion
            "section_path": section_path,
            "parent_chunk_id": parent_chunk_id,
            "chunk_type": chunk_type,
            "content_type": content_type,
            "source_page_start": int(page_start),
            "source_page_end": int(page_end),
            "error_codes": error_codes,
            "has_conditions": has_conditions,
            "has_safety_warning": has_warning,
            "content_hash": content_hash,
        }
