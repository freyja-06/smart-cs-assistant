"""Week 2 stub for manual search; no database or provider calls."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SearchUserManualsInput(BaseModel):
    query: str = Field(
        ..., min_length=1, description="Câu hỏi hoặc từ khóa trong hướng dẫn sử dụng"
    )
    product_model: str | None = Field(
        default=None, description="Mã model sản phẩm (ví dụ: T2310VBTN)"
    )
    doc_type: Literal["manual"] = Field(
        default="manual", description="Chỉ tìm tài liệu hướng dẫn sử dụng"
    )
    top_k: int = Field(
        default=5, ge=1, le=20, description="Số lượng chunks tối đa cần trả về"
    )


class ManualSearchResult(BaseModel):
    model_config = ConfigDict(revalidate_instances="always")

    content: str = Field(..., description="Nội dung đoạn hướng dẫn")
    file_name: str = Field(..., description="Tên file tài liệu gốc")
    page_number: int = Field(..., ge=1, description="Số trang trong tài liệu gốc")
    section_title: str = Field(..., description="Tiêu đề mục trong tài liệu")
    similarity_score: float = Field(
        ..., ge=0.0, le=1.0, description="Điểm tương đồng ngữ nghĩa Cosine"
    )


async def search_user_manuals(
    params: SearchUserManualsInput,
) -> list[ManualSearchResult]:
    """Return synthetic citations; replace with pgvector retrieval in Week 3."""
    model_code = params.product_model or "T2310VBTN"
    file_name = f"Manual_{model_code.replace('/', '_')}.pdf"
    results = [
        ManualSearchResult(
            content=(
                f"[STUB — dữ liệu mẫu, không phải trích dẫn thật] Model {model_code}, "
                f"truy vấn '{params.query}': Ngắt nguồn điện trước khi vệ sinh bộ lọc."
            ),
            file_name=file_name,
            page_number=12,
            section_title="Hướng dẫn bảo dưỡng & Vệ sinh định kỳ",
            similarity_score=0.89,
        ),
        ManualSearchResult(
            content=(
                "[STUB — dữ liệu mẫu, không phải trích dẫn thật] "
                "Không dùng tay ướt chạm vào phích cắm điện."
            ),
            file_name=file_name,
            page_number=4,
            section_title="Cảnh báo an toàn",
            similarity_score=0.82,
        ),
    ]
    return results[: params.top_k]
