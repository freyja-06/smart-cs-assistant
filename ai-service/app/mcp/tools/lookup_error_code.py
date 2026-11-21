from app.core.hybrid_search import (
    execute_hybrid_rrf_search,
    extract_structured_error_guidance,
)
from app.mcp.tools.sources import indexed_source
from pydantic import BaseModel, ConfigDict, Field, field_validator


class LookupErrorCodeInput(BaseModel):
    error_code: str = Field(
        ...,
        min_length=1,
        pattern=r"^[A-Za-z]{1,4}[0-9]{0,3}$",
        description="Mã lỗi cụ thể như OE, IE, dE hoặc UE; không truyền toàn bộ mô tả triệu chứng.",
    )
    product_model: str | None = None
    symptom_description: str | None = None

    @field_validator("error_code", mode="before")
    @classmethod
    def strip_error_code(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value


class ErrorCodeSource(BaseModel):
    model_config = ConfigDict(revalidate_instances="always")

    file_name: str
    page_number: int = Field(ge=1)
    doc_type: str
    section_title: str | None = None
    snippet: str | None = None


class ErrorCodeLookupResult(BaseModel):
    model_config = ConfigDict(revalidate_instances="always")

    cause: str
    steps: list[str] = Field(min_length=1)
    safety_notes: list[str]
    source: ErrorCodeSource
    citations: list[ErrorCodeSource]


async def lookup_error_code(
    params: LookupErrorCodeInput,
) -> ErrorCodeLookupResult | None:
    code = params.error_code.strip().upper()
    if not code:
        return None
    combined_query = (
        f"Mã lỗi {code} {params.symptom_description}"
        if params.symptom_description
        else f"Bảng mã lỗi {code} nguyên nhân cách khắc phục"
    )
    rows = await execute_hybrid_rrf_search(
        query_text=combined_query,
        doc_type=None,
        product_model=params.product_model,
        exact_keyword=code,
        top_k=3,
        vector_weight=1.0,
        fts_weight=1.35,
    )
    grounded = [
        (row, source) for row in rows if (source := indexed_source(row)) is not None
    ]
    if not grounded:
        return None
    cause, steps, safety_notes = extract_structured_error_guidance(
        code, [row for row, _ in grounded]
    )
    citations = [ErrorCodeSource(**source) for _, source in grounded]
    return ErrorCodeLookupResult(
        cause=cause,
        steps=steps,
        safety_notes=safety_notes,
        source=citations[0],
        citations=citations,
    )
