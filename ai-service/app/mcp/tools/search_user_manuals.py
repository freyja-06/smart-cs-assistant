from typing import Literal

from app.core.hybrid_search import execute_hybrid_rrf_search
from app.mcp.tools.sources import indexed_source
from pydantic import BaseModel, ConfigDict, Field


class SearchUserManualsInput(BaseModel):
    query: str = Field(..., min_length=1, description="Câu hỏi hoặc từ khóa")
    product_model: str | None = Field(
        default=None,
        description="Mã model chính xác (ví dụ T2310VBTN); bỏ qua nếu không biết mã model chính xác. Không dùng tên hãng hoặc dòng máy.",
    )
    brand: str | None = Field(
        default=None,
        description="Tên hãng chính xác hoặc tên hãng đã chuẩn hóa từ catalog, ví dụ Panasonic hoặc Philips.",
    )
    doc_type: Literal["manual"] = "manual"
    top_k: int = Field(default=5, ge=1, le=20)


class ManualSearchResult(BaseModel):
    model_config = ConfigDict(revalidate_instances="always")

    content: str
    file_name: str
    page_number: int = Field(ge=1)
    doc_type: Literal["manual"]
    section_title: str | None = None
    similarity_score: float = Field(ge=0.0, le=1.0)


async def search_user_manuals(
    params: SearchUserManualsInput,
) -> list[ManualSearchResult]:
    rows = await execute_hybrid_rrf_search(
        query_text=params.query,
        doc_type=params.doc_type,
        product_model=params.product_model,
        brand=params.brand,
        top_k=params.top_k,
        vector_weight=1.0,
        fts_weight=0.7,
    )
    return [
        ManualSearchResult(
            **source, content=row["content"], similarity_score=row["similarity_score"]
        )
        for row in rows
        if (source := indexed_source(row)) is not None
    ]
