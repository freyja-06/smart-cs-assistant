# File: ai-service/app/core/hybrid_search.py
import re
from typing import Any

from app.config import FIXED_EMBEDDING_DIMENSION
from app.core.database import AsyncSessionLocal
from app.core.dependencies import get_embedding_service
from app.core.ingest_service import _validate_batch_vectors
from app.core.telemetry import trace_span
from app.services.base import BaseEmbeddingService
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

RRF_K = 60


async def execute_hybrid_rrf_search(
    query_text: str,
    *,
    doc_type: str | None = None,
    product_model: str | None = None,
    include_general_docs: bool = False,
    exact_keyword: str | None = None,
    top_k: int = 5,
    vector_weight: float = 1.0,
    fts_weight: float = 0.8,
    db: AsyncSession | None = None,
    embedding_service: BaseEmbeddingService | None = None,
) -> list[dict[str, Any]]:
    """
    Thực hiện Hybrid Search (pgvector HNSW + PostgreSQL tsvector GIN) hợp nhất bằng RRF.
    Chỉ truy vấn các chunks đã nhúng xong vector (embedding IS NOT NULL).
    """
    svc = embedding_service or get_embedding_service()
    async with trace_span("query_embedding", {"query_text_len": len(query_text)}):
        embed_res = await svc.embed(query_text)
    raw_vecs = embed_res.get("embedding") if isinstance(embed_res, dict) else None
    validated = _validate_batch_vectors(
        batch_vectors=raw_vecs,
        expected_count=1,
        batch_index=0,
        expected_dim=FIXED_EMBEDDING_DIMENSION,
    )
    query_vec_str = "[" + ",".join(f"{float(v):.8f}" for v in validated[0]) + "]"

    # Số ứng viên lấy từ mỗi nhánh trước khi hợp nhất RRF
    candidate_pool = max(top_k * 4, 20)

    sql = text("""
        WITH filtered_chunks AS (
            SELECT
                id,
                document_id,
                chunk_index,
                content,
                metadata,
                embedding,
                coalesce(fts, to_tsvector('simple', coalesce(content, ''))) AS fts_vec
            FROM document_chunks
            WHERE embedding IS NOT NULL
              AND (
                  CAST(:doc_type AS text) IS NULL
                  OR metadata->>'doc_type' = CAST(:doc_type AS text)
              )
              AND (
                  CAST(:product_model AS text) IS NULL
                  OR lower(coalesce(metadata->>'product_model', '')) = lower(CAST(:product_model AS text))
                  OR (
                      CAST(:include_general AS boolean) = TRUE
                      AND (metadata->>'product_model' IS NULL OR metadata->>'product_model' = '')
                  )
              )
        ),
        vector_ranked AS (
            SELECT
                id,
                (1.0 - (embedding <=> CAST(:query_vec AS vector))) AS vector_sim,
                ROW_NUMBER() OVER (ORDER BY embedding <=> CAST(:query_vec AS vector) ASC) AS vec_rank
            FROM filtered_chunks
            ORDER BY embedding <=> CAST(:query_vec AS vector) ASC
            LIMIT :candidate_pool
        ),
        fts_candidates AS (
            SELECT
                id,
                (
                    ts_rank_cd(fts_vec, plainto_tsquery('simple', :query_text))
                    + CASE
                        WHEN CAST(:exact_kw AS text) IS NOT NULL
                             AND content ILIKE ('%' || CAST(:exact_kw AS text) || '%')
                        THEN 1.5
                        ELSE 0.0
                      END
                ) AS fts_score
            FROM filtered_chunks
            WHERE
                fts_vec @@ plainto_tsquery('simple', :query_text)
                OR (
                    CAST(:exact_kw AS text) IS NOT NULL
                    AND content ILIKE ('%' || CAST(:exact_kw AS text) || '%')
                )
        ),
        fts_ranked AS (
            SELECT
                id,
                fts_score,
                ROW_NUMBER() OVER (ORDER BY fts_score DESC) AS fts_rank
            FROM fts_candidates
            WHERE fts_score > 0
            ORDER BY fts_score DESC
            LIMIT :candidate_pool
        ),
        rrf_combined AS (
            SELECT
                coalesce(v.id, f.id) AS id,
                coalesce(v.vector_sim, 0.0) AS vector_sim,
                coalesce(f.fts_score, 0.0) AS fts_score,
                v.vec_rank,
                f.fts_rank,
                (
                    CASE WHEN v.vec_rank IS NOT NULL
                         THEN CAST(:vec_weight AS float) / (CAST(:rrf_k AS float) + v.vec_rank)
                         ELSE 0.0
                    END
                    +
                    CASE WHEN f.fts_rank IS NOT NULL
                         THEN CAST(:fts_weight AS float) / (CAST(:rrf_k AS float) + f.fts_rank)
                         ELSE 0.0
                    END
                ) AS rrf_score
            FROM vector_ranked v
            FULL OUTER JOIN fts_ranked f ON v.id = f.id
        )
        SELECT
            fc.id,
            fc.document_id,
            fc.chunk_index,
            fc.content,
            fc.metadata,
            c.vector_sim,
            c.fts_score,
            c.rrf_score
        FROM rrf_combined c
        JOIN filtered_chunks fc ON fc.id = c.id
        ORDER BY c.rrf_score DESC, c.vector_sim DESC
        LIMIT :top_k;
        """)

    escaped_exact_kw = (
        exact_keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        if exact_keyword
        else None
    )

    params = {
        "doc_type": doc_type,
        "product_model": product_model,
        "include_general": include_general_docs,
        "exact_kw": escaped_exact_kw,
        "query_vec": query_vec_str,
        "query_text": query_text,
        "candidate_pool": candidate_pool,
        "vec_weight": vector_weight,
        "fts_weight": fts_weight,
        "rrf_k": RRF_K,
        "top_k": top_k,
    }

    async def _run_query(session: AsyncSession) -> list[dict[str, Any]]:
        async with trace_span(
            "postgres_rrf_query", {"candidate_pool": candidate_pool, "top_k": top_k}
        ):
            rows = (await session.execute(sql, params)).mappings().all()
        results: list[dict[str, Any]] = []
        for row in rows:
            meta = dict(row["metadata"] or {})
            vec_sim = max(0.0, min(1.0, float(row["vector_sim"] or 0.0)))
            results.append(
                {
                    "chunk_id": str(row["id"]),
                    "document_id": (
                        str(row["document_id"]) if row["document_id"] else None
                    ),
                    "chunk_index": int(row["chunk_index"] or 0),
                    "content": str(row["content"]),
                    "metadata": meta,
                    "file_name": str(meta.get("file_name") or "Unknown_Document.pdf"),
                    "page_number": max(1, int(meta.get("page_number") or 1)),
                    "section_title": str(meta.get("section_title") or "General"),
                    "similarity_score": round(vec_sim, 4),
                    "rrf_score": round(float(row["rrf_score"] or 0.0), 6),
                }
            )
        return results

    if db is not None:
        return await _run_query(db)

    async with AsyncSessionLocal() as own_session:
        return await _run_query(own_session)


def extract_structured_error_guidance(
    code: str, chunks: list[dict[str, Any]]
) -> tuple[str, list[str], list[str]]:
    """
    Phân tách nội dung chunk tìm được thành:
    - cause: Nguyên nhân lỗi
    - steps: Danh sách các bước kiểm tra / khắc phục tại nhà
    - safety_notes: Các cảnh báo an toàn bắt buộc
    """
    combined_text = "\n".join(c["content"] for c in chunks if c.get("content")).strip()
    lines = [line.strip() for line in combined_text.splitlines() if line.strip()]

    cause_candidates: list[str] = []
    steps: list[str] = []
    safety_notes: list[str] = []

    safety_pattern = re.compile(
        r"(cảnh báo|an toàn|ngắt nguồn|rút phích|điện giật|khóa van|warning|caution|safety)",
        re.IGNORECASE,
    )
    step_pattern = re.compile(
        r"^(?:bước\s*\d+|[-•*]|\d+[.)])\s*(.+)$",
        re.IGNORECASE,
    )

    for line in lines:
        if safety_pattern.search(line):
            if line not in safety_notes:
                safety_notes.append(line)
            continue

        step_match = step_pattern.match(line)
        if step_match:
            cleaned_step = step_match.group(1).strip()
            if len(cleaned_step) >= 5 and cleaned_step not in steps:
                steps.append(cleaned_step)
            continue

        if code.lower() in line.lower() or len(cause_candidates) < 2:
            cause_candidates.append(line)

    cause = " ".join(cause_candidates[:2]) if cause_candidates else combined_text[:300]

    if not steps:
        # Tách theo câu nếu tài liệu trình bày dạng đoạn văn
        sentences = [
            s.strip()
            for s in re.split(r"(?<=[.!?])\s+|\n+", combined_text)
            if len(s.strip()) >= 12
        ]
        steps = sentences[:4] if sentences else [combined_text[:200]]

    if not safety_notes:
        safety_notes = [
            "Ngắt nguồn điện (rút phích cắm) trước khi kiểm tra hoặc vệ sinh thiết bị.",
            "Không tự ý tháo rời bo mạch hoặc linh kiện bên trong nếu không có chuyên môn.",
        ]

    return cause, steps[:6], safety_notes[:4]
