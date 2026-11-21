# File: ai-service/app/core/hybrid_search.py
import logging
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

logger = logging.getLogger(__name__)

RRF_K = 60
MIN_SIMILARITY = 0.65
MODEL_SCOPED_MIN_SIMILARITY = 0.45
BRAND_SCOPED_MIN_SIMILARITY = 0.50


async def execute_hybrid_rrf_search(
    query_text: str,
    *,
    doc_type: str | None = None,
    product_model: str | None = None,
    brand: str | None = None,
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

    sql = text(
        """
        WITH filtered_chunks AS (
            SELECT
                document_chunks.id,
                document_chunks.document_id,
                document_chunks.chunk_index,
                document_chunks.content,
                document_chunks.metadata,
                document_chunks.embedding,
                coalesce(document_chunks.fts, to_tsvector('simple', coalesce(document_chunks.content, ''))) AS fts_vec
            FROM document_chunks
            JOIN knowledge_documents source_doc
              ON source_doc.id = document_chunks.document_id
            LEFT JOIN products source_product
              ON source_product.id = source_doc.product_id
            WHERE document_chunks.embedding IS NOT NULL
              AND source_doc.status = 'completed'
              AND (
                  CAST(:doc_type AS text) IS NULL
                  OR document_chunks.metadata->>'doc_type' = CAST(:doc_type AS text)
              )
              AND (
                  CAST(:product_model AS text) IS NULL
                  OR lower(coalesce(document_chunks.metadata->>'product_model', '')) = lower(CAST(:product_model AS text))
                  OR lower(coalesce(source_product.model_code, '')) = lower(CAST(:product_model AS text))
                  OR (
                      CAST(:include_general AS boolean) = TRUE
                      AND (document_chunks.metadata->>'product_model' IS NULL OR document_chunks.metadata->>'product_model' = '')
                      AND EXISTS (
                          SELECT 1
                          FROM products requested_product
                          JOIN knowledge_documents requested_doc
                            ON requested_doc.product_id = requested_product.id
                          JOIN knowledge_documents policy_doc
                            ON policy_doc.id = document_chunks.document_id
                          LEFT JOIN products policy_product
                            ON policy_product.id = policy_doc.product_id
                          WHERE lower(requested_product.model_code) = lower(CAST(:product_model AS text))
                            AND (
                                lower(coalesce(policy_product.manufacturer, ''))
                                  = lower(coalesce(requested_product.manufacturer, ''))
                                OR (
                                    nullif(trim(policy_product.manufacturer), '') IS NULL
                                    AND position(
                                        lower(coalesce(requested_product.manufacturer, ''))
                                        IN lower(policy_doc.file_name)
                                    ) > 0
                                )
                            )
                      )
                  )
              )
              AND (
                  CAST(:exact_pattern AS text) IS NULL
                  OR content ~* CAST(:exact_pattern AS text)
              )
              AND (
                  CAST(:brand AS text) IS NULL
                  OR EXISTS (
                      SELECT 1
                      FROM knowledge_documents kd
                      LEFT JOIN products p ON p.id = kd.product_id
                      WHERE kd.id = document_chunks.document_id
                        AND (
                            lower(coalesce(p.manufacturer, '')) = lower(CAST(:brand AS text))
                            OR (
                                nullif(trim(p.manufacturer), '') IS NULL
                                AND kd.file_name ~* CAST(:brand_pattern AS text)
                            )
                        )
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
                        WHEN CAST(:exact_pattern AS text) IS NOT NULL
                             AND content ~* CAST(:exact_pattern AS text)
                        THEN 1.5
                        ELSE 0.0
                      END
                ) AS fts_score
            FROM filtered_chunks
            WHERE
                fts_vec @@ plainto_tsquery('simple', :query_text)
                OR (
                    CAST(:exact_pattern AS text) IS NOT NULL
                    AND content ~* CAST(:exact_pattern AS text)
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
        """
    )

    def token_pattern(value: str | None) -> str | None:
        if not value:
            return None
        return rf"(^|[^[:alnum:]]){re.escape(value)}($|[^[:alnum:]])"

    params = {
        "doc_type": doc_type,
        "product_model": product_model,
        "brand": brand,
        "brand_pattern": token_pattern(brand),
        "exact_pattern": token_pattern(exact_keyword),
        "include_general": include_general_docs,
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
        discarded_low_similarity = 0
        for row in rows:
            meta = dict(row["metadata"] or {})
            vec_sim = max(0.0, min(1.0, float(row["vector_sim"] or 0.0)))
            minimum_similarity = (
                MODEL_SCOPED_MIN_SIMILARITY
                if product_model
                else BRAND_SCOPED_MIN_SIMILARITY if brand else MIN_SIMILARITY
            )
            if vec_sim < minimum_similarity and not exact_keyword:
                discarded_low_similarity += 1
                continue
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
        logger.info(
            "Hybrid search candidate diagnostics",
            extra={
                "sql_rows": len(rows),
                "discarded_low_similarity": discarded_low_similarity,
                "returned_rows": len(results),
                "product_model": product_model,
                "doc_type": doc_type,
                "query_text": query_text,
                "exact_keyword": exact_keyword,
            },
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

    return cause, steps[:6], safety_notes[:4]
