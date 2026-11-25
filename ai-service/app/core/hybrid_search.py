# File: ai-service/app/core/hybrid_search.py
import logging
import re
import uuid
from typing import Any, Literal

from app.config import FIXED_EMBEDDING_DIMENSION
from app.core.database import AsyncSessionLocal
from app.core.dependencies import get_embedding_service
from app.core.ingest_service import _validate_batch_vectors
from app.core.telemetry import trace_span
from app.services.base import BaseEmbeddingService
from app.services.query_engine.query_normalizer import error_code_token_pattern
from sqlalchemy import Boolean, Text, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY as PG_ARRAY
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)
RRF_K = 60
MIN_SIMILARITY = 0.65
MODEL_SCOPED_MIN_SIMILARITY = 0.45
BRAND_SCOPED_MIN_SIMILARITY = 0.50

_VIETNAMESE_STOPWORDS = frozenset(
    {
        "l\u00e0",
        "g\u00ec",
        "b\u1ecb",
        "th\u1ebf",
        "n\u00e0o",
        "nh\u01b0",
        "v\u1eady",
        "th\u00ec",
        "sao",
        "c\u1ee7a",
        "cho",
        "t\u00f4i",
        "m\u00ecnh",
        "b\u1ea1n",
        "c\u00f3",
        "kh\u00f4ng",
        "\u0111\u01b0\u1ee3c",
        "khi",
        "v\u00e0",
        "ho\u1eb7c",
        "hay",
        "\u1edf",
        "t\u1ea1i",
        "v\u1edbi",
        "c\u1ea7n",
        "ph\u1ea3i",
        "l\u00e0m",
        "h\u1ecfi",
        "bi\u1ebft",
        "xem",
        "v\u1ec1",
        "n\u00e0y",
        "\u0111\u00f3",
        "kia",
        "nh\u00e9",
        "\u1ea1",
        "\u01a1i",
    }
)


def _parse_valid_uuids(raw_ids: list[str] | None) -> list[uuid.UUID]:
    if not raw_ids:
        return []
    return [uuid.UUID(str(item)) for item in raw_ids]


def build_lexical_tsquery(
    query_text: str, exact_keyword: str | None = None
) -> str | None:
    tokens = re.findall(r"[^\W_]+", query_text.casefold(), flags=re.UNICODE)
    content = list(
        dict.fromkeys(
            t for t in tokens if len(t) >= 2 and t not in _VIETNAMESE_STOPWORDS
        )
    )
    exact = (
        list(
            dict.fromkeys(
                re.findall(r"[^\W_]+", exact_keyword.casefold(), flags=re.UNICODE)
            )
        )
        if exact_keyword
        else []
    )
    parts = []
    if exact:
        parts.append("(" + " & ".join(exact) + ")")
    remaining = [t for t in content if t not in exact][:12]
    if remaining:
        parts.append("(" + " | ".join(remaining) + ")")
    return " & ".join(parts) or None


def _passes_similarity_gate(
    *,
    vector_score: float,
    threshold: float,
    exact_keyword: str | None,
    rrf_score: float,
    min_rrf_score: float | None,
) -> bool:
    """Accept exact hits, vector hits, or fusion hits above the RRF floor."""
    if exact_keyword:
        return True
    if vector_score >= threshold:
        return True
    return min_rrf_score is not None and rrf_score >= min_rrf_score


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
    query_embedding: list[float] | None = None,
    document_ids: list[str] | None = None,
    doc_types: list[str] | None = None,
    rrf_k: int = RRF_K,
    exact_keyword_boost: float = 1.5,
    min_similarity: float | None = None,
    min_rrf_score: float | None = None,
    iterative_scan_mode: Literal["off", "relaxed_order", "strict_order"] = "off",
    max_scan_tuples: int = 20_000,
) -> list[dict[str, Any]]:
    parsed_doc_ids = _parse_valid_uuids(document_ids)
    svc = embedding_service or get_embedding_service()
    if query_embedding is None:
        async with trace_span("query_embedding", {"query_text_len": len(query_text)}):
            response = await svc.embed(query_text)
        raw = response.get("embedding") if isinstance(response, dict) else None
    else:
        raw = [query_embedding]
    validated = _validate_batch_vectors(
        raw, expected_count=1, batch_index=0, expected_dim=FIXED_EMBEDDING_DIMENSION
    )
    query_vec = "[" + ",".join(f"{float(v):.8f}" for v in validated[0]) + "]"
    candidate_pool = max(top_k * 4, 20)

    def token_pattern(
        value: str | None, *, allow_error_separator: bool = False
    ) -> str | None:
        if not value:
            return None
        body = (
            error_code_token_pattern(value)
            if allow_error_separator
            else re.escape(value)
        )
        return rf"(^|[^[:alnum:]]){body}($|[^[:alnum:]])"

    raw_sql = """
    WITH filtered_chunks AS (
      SELECT dc.id, dc.document_id, dc.chunk_index, dc.content, dc.metadata, dc.embedding,
             coalesce(dc.fts, to_tsvector('simple', coalesce(dc.content, ''))) AS fts_vec,
             source_doc.status AS source_status
      FROM document_chunks dc JOIN knowledge_documents source_doc ON source_doc.id = dc.document_id
      LEFT JOIN products source_product ON source_product.id = source_doc.product_id
      WHERE dc.embedding IS NOT NULL AND source_doc.status = 'completed'
        AND (CAST(:doc_type AS text) IS NULL OR dc.metadata->>'doc_type' = CAST(:doc_type AS text))
        AND (CAST(:product_model AS text) IS NULL OR lower(coalesce(dc.metadata->>'product_model','')) = lower(CAST(:product_model AS text)) OR lower(coalesce(source_product.model_code,'')) = lower(CAST(:product_model AS text)) OR (CAST(:include_general AS boolean) = TRUE AND (dc.metadata->>'product_model' IS NULL OR dc.metadata->>'product_model' = '') AND source_doc.product_id IS NULL))
        AND (CAST(:brand AS text) IS NULL OR lower(coalesce(source_product.manufacturer,'')) = lower(CAST(:brand AS text)) OR source_doc.file_name ~* CAST(:brand_pattern AS text))
        AND (:has_document_ids = FALSE OR dc.document_id = ANY(:document_ids))
        AND (:has_doc_types = FALSE OR dc.metadata->>'doc_type' = ANY(:doc_types))
    ), vector_ranked AS (
      SELECT id, (1.0 - (embedding <=> CAST(:query_vec AS vector))) AS vector_sim,
             row_number() OVER (ORDER BY embedding <=> CAST(:query_vec AS vector)) AS vec_rank
      FROM filtered_chunks ORDER BY embedding <=> CAST(:query_vec AS vector) LIMIT :candidate_pool
    ), fts_candidates AS (
      SELECT id, CASE WHEN CAST(:fts_query AS text) IS NOT NULL THEN ts_rank_cd(fts_vec, to_tsquery('simple', CAST(:fts_query AS text))) ELSE 0.0 END + CASE WHEN CAST(:exact_pattern AS text) IS NOT NULL AND content ~* CAST(:exact_pattern AS text) THEN CAST(:exact_keyword_boost AS float) ELSE 0.0 END AS fts_score,
             (CAST(:exact_pattern AS text) IS NOT NULL AND content ~* CAST(:exact_pattern AS text)) AS exact_match_hit
      FROM filtered_chunks WHERE (CAST(:fts_query AS text) IS NOT NULL AND fts_vec @@ to_tsquery('simple', CAST(:fts_query AS text))) OR (CAST(:exact_pattern AS text) IS NOT NULL AND content ~* CAST(:exact_pattern AS text))
    ), fts_ranked AS (SELECT id, fts_score, exact_match_hit, row_number() OVER (ORDER BY fts_score DESC) AS fts_rank FROM fts_candidates WHERE fts_score > 0 ORDER BY fts_score DESC LIMIT :candidate_pool),
    combined AS (SELECT coalesce(v.id,f.id) AS id, coalesce(v.vector_sim,0.0) AS vector_sim, coalesce(f.fts_score,0.0) AS fts_score, coalesce(f.exact_match_hit,FALSE) AS exact_match_hit, v.vec_rank, f.fts_rank, CASE WHEN v.vec_rank IS NOT NULL THEN CAST(:vec_weight AS double precision) / CAST(:rrf_k + v.vec_rank AS double precision) ELSE 0.0 END + CASE WHEN f.fts_rank IS NOT NULL THEN CAST(:fts_weight AS double precision) / CAST(:rrf_k + f.fts_rank AS double precision) ELSE 0.0 END AS rrf_score FROM vector_ranked v FULL OUTER JOIN fts_ranked f ON v.id=f.id)
    SELECT fc.id, fc.document_id, fc.chunk_index, fc.content, fc.metadata, fc.source_status, c.vector_sim, c.fts_score, c.exact_match_hit, c.rrf_score FROM combined c JOIN filtered_chunks fc ON fc.id=c.id ORDER BY CASE WHEN CAST(:exact_pattern AS text) IS NOT NULL AND c.exact_match_hit THEN 1 ELSE 0 END DESC, CASE WHEN CAST(:exact_pattern AS text) IS NULL THEN c.vector_sim ELSE c.rrf_score END DESC, c.vector_sim DESC LIMIT :top_k
    """
    sql = text(raw_sql).bindparams(
        bindparam("has_document_ids", type_=Boolean),
        bindparam("document_ids", type_=PG_ARRAY(PG_UUID(as_uuid=True))),
        bindparam("has_doc_types", type_=Boolean),
        bindparam("doc_types", type_=PG_ARRAY(Text)),
        bindparam("include_general", type_=Boolean),
    )
    params = {
        "doc_type": doc_type,
        "product_model": product_model,
        "brand": brand,
        "brand_pattern": token_pattern(brand),
        "exact_pattern": token_pattern(exact_keyword, allow_error_separator=True),
        "include_general": include_general_docs,
        "query_vec": query_vec,
        "query_text": query_text,
        "fts_query": build_lexical_tsquery(query_text, exact_keyword),
        "exact_keyword_boost": exact_keyword_boost,
        "candidate_pool": candidate_pool,
        "vec_weight": vector_weight,
        "fts_weight": fts_weight,
        "rrf_k": rrf_k,
        "top_k": top_k,
        "has_document_ids": bool(parsed_doc_ids),
        "document_ids": parsed_doc_ids,
        "has_doc_types": bool(doc_types),
        "doc_types": list(doc_types or []),
    }

    async def _run_query(session: AsyncSession):
        if iterative_scan_mode != "off":
            await session.execute(
                text("SELECT set_config('hnsw.iterative_scan', :mode, true)"),
                {"mode": iterative_scan_mode},
            )
            await session.execute(
                text("SELECT set_config('hnsw.max_scan_tuples', :cap, true)"),
                {"cap": str(max_scan_tuples)},
            )
        async with trace_span(
            "postgres_rrf_query", {"candidate_pool": candidate_pool, "top_k": top_k}
        ):
            rows = (await session.execute(sql, params)).mappings().all()
        threshold = (
            min_similarity
            if min_similarity is not None
            else (
                MODEL_SCOPED_MIN_SIMILARITY
                if (product_model or parsed_doc_ids)
                else BRAND_SCOPED_MIN_SIMILARITY if brand else MIN_SIMILARITY
            )
        )
        result = []
        for row in rows:
            meta = dict(row["metadata"] or {})
            vec = max(0.0, min(1.0, float(row["vector_sim"] or 0.0)))
            rrf = float(row["rrf_score"] or 0.0)
            if not _passes_similarity_gate(
                vector_score=vec,
                threshold=threshold,
                exact_keyword=exact_keyword,
                rrf_score=rrf,
                min_rrf_score=min_rrf_score,
            ):
                continue
            result.append(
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
                    "similarity_score": round(vec, 4),
                    "rrf_score": round(float(row["rrf_score"] or 0.0), 6),
                    "vector_score": round(vec, 4),
                    "lexical_score": round(float(row.get("fts_score") or 0.0), 4),
                    "exact_match_hit": bool(row.get("exact_match_hit", False)),
                    "doc_type": str(meta.get("doc_type") or "other"),
                    "product_model": meta.get("product_model"),
                    "source_status": str(row.get("source_status") or "completed"),
                }
            )
        logger.info(
            "Hybrid search candidate diagnostics",
            extra={
                "sql_rows": len(rows),
                "discarded_low_similarity": sum(
                    1
                    for row in rows
                    if float(row.get("vector_sim") or 0.0) < threshold
                    and not exact_keyword
                ),
                "returned_rows": len(result),
                "product_model": product_model,
                "doc_type": doc_type,
            },
        )
        return result

    if db is not None:
        return await _run_query(db)
    async with AsyncSessionLocal() as session:
        return await _run_query(session)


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
