import asyncio

from app.core.hybrid_search import execute_hybrid_rrf_search
from app.mcp.tools.brands import brand_scope, is_all_brands_query
from app.mcp.tools.sources import indexed_source
from pydantic import BaseModel, ConfigDict, Field


class CheckWarrantyPolicyInput(BaseModel):
    product_model: str | None = Field(default=None, min_length=1)
    query: str = Field(..., min_length=1)


class WarrantyPolicyChunk(BaseModel):
    model_config = ConfigDict(revalidate_instances="always")

    content: str
    file_name: str
    page_number: int = Field(ge=1)
    doc_type: str = "warranty_policy"
    section_title: str | None = None
    snippet: str | None = None


_EXCLUSION_KEYWORDS = (
    "không thuộc điều kiện bảo hành",
    "không bao gồm",
    "không áp dụng",
    "không được bảo hành",
)
ALL_BRANDS_TOP_K = 1000


def _exclusion_keywords(query: str) -> tuple[str, ...]:
    normalized = query.casefold()
    return (
        _EXCLUSION_KEYWORDS
        if any(phrase in normalized for phrase in _EXCLUSION_KEYWORDS)
        else ()
    )


def _focus_exclusion_content(content: str) -> str:
    normalized = content.casefold()
    positions = [
        normalized.find(phrase)
        for phrase in _EXCLUSION_KEYWORDS
        if normalized.find(phrase) >= 0
    ]
    if not positions:
        return content
    first_position = min(positions)
    last_position = max(positions)
    start = content.rfind("\n", 0, first_position) + 1
    end = min(len(content), last_position + 600)
    next_line = content.find("\n", end)
    if next_line >= 0:
        end = next_line
    lines = content[start:end].strip().splitlines()
    guidance_markers = (
        "nên dùng",
        "không dùng cho nội dung",
        "thời gian hiển thị",
        "không nên vượt quá",
    )
    return "\n".join(
        line
        for line in lines
        if not any(marker in line.casefold() for marker in guidance_markers)
    ).strip()


async def _search_policy_scope(
    query: str,
    *,
    product_model: str | None,
    brand: str | None,
    exact_keyword: str | None = None,
    top_k: int = 5,
) -> list[dict]:
    rows = await execute_hybrid_rrf_search(
        query_text=" ".join(
            part for part in (product_model, query, exact_keyword) if part
        ),
        doc_type="warranty_policy",
        product_model=product_model,
        brand=brand,
        include_general_docs=True,
        exact_keyword=exact_keyword,
        top_k=top_k,
        vector_weight=1.0,
        fts_weight=0.8,
    )
    if not exact_keyword:
        return rows

    matching_rows = [
        row
        for row in rows
        if exact_keyword in str(row.get("content") or "").casefold()
        and (
            "bảo hành" in str(row.get("content") or "").casefold()
            or "bảo hành"
            in str((row.get("metadata") or {}).get("section_title") or "").casefold()
        )
    ]
    return matching_rows


async def check_warranty_policy(
    params: CheckWarrantyPolicyInput,
) -> list[WarrantyPolicyChunk]:
    all_brands = is_all_brands_query(params.query)
    brand = None if all_brands else brand_scope(params.query)
    product_model = None if all_brands else params.product_model
    if not product_model and not brand and not all_brands:
        return []

    exclusion_keywords = _exclusion_keywords(params.query)
    if exclusion_keywords:
        scoped_rows = await asyncio.gather(
            *(
                _search_policy_scope(
                    params.query,
                    product_model=product_model,
                    brand=brand,
                    exact_keyword=exact_keyword,
                    top_k=ALL_BRANDS_TOP_K if all_brands else 5,
                )
                for exact_keyword in exclusion_keywords
            )
        )
        rows = [row for result in scoped_rows for row in result]
    else:
        rows = await _search_policy_scope(
            params.query,
            product_model=product_model,
            brand=brand,
            top_k=ALL_BRANDS_TOP_K if all_brands else 5,
        )

    chunks: list[WarrantyPolicyChunk] = []
    seen: set[tuple[str, int, str]] = set()
    for row in rows:
        prepared_row = dict(row)
        if exclusion_keywords:
            prepared_row["content"] = _focus_exclusion_content(
                str(row.get("content") or "")
            )
        source = indexed_source(prepared_row)
        if source is None:
            continue
        key = (
            str(source["file_name"]),
            int(source["page_number"]),
            str(source.get("snippet") or prepared_row["content"]),
        )
        if key in seen:
            continue
        seen.add(key)
        chunks.append(
            WarrantyPolicyChunk(
                content=prepared_row["content"],
                file_name=source["file_name"],
                page_number=source["page_number"],
                doc_type=source["doc_type"],
                section_title=source.get("section_title"),
                snippet=source.get("snippet"),
            )
        )
    return chunks
