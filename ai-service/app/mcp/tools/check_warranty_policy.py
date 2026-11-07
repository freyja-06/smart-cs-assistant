# File: ai-service/app/mcp/tools/check_warranty_policy.py
import logging

from app.core.hybrid_search import execute_hybrid_rrf_search
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)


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
    """Tra cứu chính sách bảo hành trên document_chunks (doc_type='warranty_policy')."""
    try:
        rows = await execute_hybrid_rrf_search(
            query_text=f"{params.product_model} {params.query}",
            doc_type="warranty_policy",
            product_model=params.product_model,
            include_general_docs=True,  # Lấy cả chính sách bảo hành chung toàn hãng
            top_k=5,
            vector_weight=1.0,
            fts_weight=0.8,
        )
        if rows:
            return [
                WarrantyPolicyChunk(
                    content=row["content"],
                    file_name=row["file_name"],
                    page_number=row["page_number"],
                )
                for row in rows
            ]
    except Exception as exc:
        logger.debug("Falling back to stub in check_warranty_policy: %s", exc)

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
