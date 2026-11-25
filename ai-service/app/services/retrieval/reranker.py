"""Deterministic reranker with word-boundary error boost and stable ties."""

import re
from typing import Any

from app.config import PipelineTuningSettings
from app.services.orchestration.state import RetrievalRequest
from app.services.query_engine.query_normalizer import error_code_token_pattern


def _has_exact_token(text: str, token: str | None) -> bool:
    if not text or not token:
        return False
    body = error_code_token_pattern(token)
    return bool(re.search(rf"(?<![A-Za-z0-9]){body}(?![A-Za-z0-9])", text, re.I))


def rerank_candidates(
    rows: list[dict[str, Any]],
    request: RetrievalRequest,
    tuning: PipelineTuningSettings,
) -> list[dict[str, Any]]:
    if not rows:
        return []
    tokens = set(
        re.findall(r"[^\W_]+", (request.query or "").casefold(), flags=re.UNICODE)
    )
    scale = max(0.001, 0.005 * tuning.rrf_exact_keyword_boost / 1.5)

    def score(row: dict[str, Any]) -> float:
        section = str(row.get("section_title") or "")
        overlap = len(
            tokens & set(re.findall(r"[^\W_]+", section.casefold(), flags=re.UNICODE))
        ) / max(1, len(tokens))
        bonus = overlap * scale
        if request.error_code and _has_exact_token(
            str(row.get("content") or ""), request.error_code
        ):
            bonus += scale * 2.5
        if (
            request.product_model
            and str(row.get("product_model") or "").casefold()
            == request.product_model.casefold()
        ):
            bonus += scale * 1.5
        if row.get("exact_match_hit"):
            bonus += scale
        return round(float(row.get("rrf_score") or 0.0) + bonus, 8)

    stable = sorted(rows, key=lambda row: str(row.get("chunk_id") or ""))
    return sorted(stable, key=score, reverse=True)[: request.top_k]
