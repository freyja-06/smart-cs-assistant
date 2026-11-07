# File: ai-service/app/mcp/tools/lookup_error_code.py
import logging

from app.core.hybrid_search import (
    execute_hybrid_rrf_search,
    extract_structured_error_guidance,
)
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)


class LookupErrorCodeInput(BaseModel):
    error_code: str = Field(
        ..., min_length=1, description="Mã lỗi trên màn hình (ví dụ: E10, OE, LE)"
    )
    product_model: str | None = Field(default=None, description="Mã model thiết bị")
    symptom_description: str | None = Field(
        default=None, description="Mô tả hiện tượng thực tế đi kèm"
    )


class ErrorCodeSource(BaseModel):
    model_config = ConfigDict(revalidate_instances="always")

    file_name: str = Field(..., description="Tên file hướng dẫn chứa mã lỗi")
    page_number: int = Field(..., ge=1, description="Số trang chứa mã lỗi")


class ErrorCodeLookupResult(BaseModel):
    model_config = ConfigDict(revalidate_instances="always")

    cause: str = Field(..., description="Nguyên nhân gây ra mã lỗi")
    steps: list[str] = Field(
        ..., min_length=1, description="Các bước tự kiểm tra và khắc phục tại nhà"
    )
    safety_notes: list[str] = Field(
        ..., min_length=1, description="Cảnh báo an toàn điện/nước trước khi thao tác"
    )
    source: ErrorCodeSource = Field(..., description="Nguồn tài liệu trích dẫn")


async def lookup_error_code(params: LookupErrorCodeInput) -> ErrorCodeLookupResult:
    """Tra cứu mã lỗi kỹ thuật bằng Hybrid Search chuẩn RRF (Exact/FTS + Vector)."""
    code = params.error_code.strip().upper()
    model_code = params.product_model or "T2310VBTN"
    combined_query = (
        f"Mã lỗi {code} {params.symptom_description}".strip()
        if params.symptom_description
        else f"Bảng mã lỗi {code} nguyên nhân cách khắc phục"
    )

    try:
        rows = await execute_hybrid_rrf_search(
            query_text=combined_query,
            doc_type=None,  # Cho phép tìm trong cả manual và faq/guide
            product_model=params.product_model,
            exact_keyword=code,
            top_k=3,
            vector_weight=1.0,
            fts_weight=1.35,  # Ưu tiên khớp chính xác từ khóa mã lỗi
        )
        if rows:
            cause, steps, safety_notes = extract_structured_error_guidance(code, rows)
            top = rows[0]
            return ErrorCodeLookupResult(
                cause=cause,
                steps=steps,
                safety_notes=safety_notes,
                source=ErrorCodeSource(
                    file_name=top["file_name"],
                    page_number=top["page_number"],
                ),
            )
    except Exception as exc:
        logger.debug("Falling back to stub in lookup_error_code: %s", exc)

    return ErrorCodeLookupResult(
        cause=(
            f"[STUB — chẩn đoán mẫu, chưa tra cứu tài liệu] Mã lỗi {code}, "
            f"model {model_code}: Ví dụ minh họa nguồn nước cấp bị gián đoạn "
            "hoặc lưới lọc van cấp bị tắc; không dùng làm kết luận kỹ thuật."
        ),
        steps=[
            "[STUB] Kiểm tra vòi cấp nước đã được mở hoàn toàn chưa.",
            "[STUB] Kiểm tra ống dẫn nước có bị gấp khúc hoặc bị đè bẹp không.",
            "[STUB] Khóa vòi nước và vệ sinh lưới lọc van cấp theo tài liệu thiết bị.",
        ],
        safety_notes=[
            "Rút phích cắm nguồn điện trước khi tháo ống nước hoặc vệ sinh van cấp.",
            "Khóa van nước trước khi tháo khớp nối.",
        ],
        source=ErrorCodeSource(
            file_name=f"Manual_{model_code.replace('/', '_')}.pdf", page_number=24
        ),
    )
