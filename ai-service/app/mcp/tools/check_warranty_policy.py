from app.core.hybrid_search import execute_hybrid_rrf_search
from app.mcp.tools.sources import indexed_source
from pydantic import BaseModel, ConfigDict, Field


class CheckWarrantyPolicyInput(BaseModel):
    product_model: str = Field(..., min_length=1)
    query: str = Field(..., min_length=1)


class WarrantyPolicyChunk(BaseModel):
    model_config = ConfigDict(revalidate_instances="always")

    content: str
    file_name: str
    page_number: int = Field(ge=1)
    doc_type: str = "warranty_policy"


async def check_warranty_policy(
    params: CheckWarrantyPolicyInput,
) -> list[WarrantyPolicyChunk]:
    rows = await execute_hybrid_rrf_search(
        query_text=f"{params.product_model} {params.query}",
        doc_type="warranty_policy",
        product_model=params.product_model,
        include_general_docs=True,
        top_k=5,
        vector_weight=1.0,
        fts_weight=0.8,
    )
    return [
        WarrantyPolicyChunk(
            content=row["content"],
            file_name=source["file_name"],
            page_number=source["page_number"],
            doc_type=source["doc_type"],
        )
        for row in rows
        if (source := indexed_source(row)) is not None
    ]
