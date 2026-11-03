"""Week 2 error-code lookup stub; hybrid search follows in Week 3."""

from pydantic import BaseModel, ConfigDict, Field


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
    """Return a synthetic diagnosis, not verified guidance for any error code."""
    code = params.error_code.strip().upper()
    model_code = params.product_model or "T2310VBTN"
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
