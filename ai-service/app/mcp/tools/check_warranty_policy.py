"""Week 2 warranty stub; real retrieval must filter doc_type=warranty_policy."""

from pydantic import BaseModel, ConfigDict, Field


class CheckWarrantyPolicyInput(BaseModel):
    product_model: str = Field(
        ..., min_length=1, description="Mã model cần tra cứu chính sách bảo hành"
    )
    query: str = Field(
        ..., min_length=1, description="Câu hỏi về thời hạn, điều kiện hoặc đổi trả"
    )


class WarrantyPolicyChunk(BaseModel):
    model_config = ConfigDict(revalidate_instances="always")

    content: str = Field(..., description="Nội dung điều khoản bảo hành")
    file_name: str = Field(..., description="Tên file chính sách bảo hành")
    page_number: int = Field(..., ge=1, description="Số trang trong chính sách")


async def check_warranty_policy(
    params: CheckWarrantyPolicyInput,
) -> list[WarrantyPolicyChunk]:
    """Return illustrative policy chunks, never an actual warranty commitment."""
    return [
        WarrantyPolicyChunk(
            content=(
                f"[STUB — chính sách giả lập, không phải cam kết] Model {params.product_model}: "
                "Ví dụ bảo hành 24 tháng kể từ ngày mua, không quá 30 tháng từ ngày "
                "xuất xưởng; động cơ Inverter / máy nén 10 năm. "
                "Cần tra cứu tài liệu chính hãng để xác nhận."
            ),
            file_name="Chinh_Sach_Bao_Hanh_Chinh_Hang_2026.pdf",
            page_number=2,
        ),
        WarrantyPolicyChunk(
            content=(
                "[STUB — chính sách giả lập, không phải cam kết] Ví dụ điều kiện từ chối: "
                "Lắp đặt sai nguồn điện, thiên tai hoặc tự ý tháo mở sửa chữa."
            ),
            file_name="Chinh_Sach_Bao_Hanh_Chinh_Hang_2026.pdf",
            page_number=5,
        ),
    ]
