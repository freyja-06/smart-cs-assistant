import unicodedata

CLARIFY_WARRANTY = (
    "Bạn muốn tìm hiểu chính sách bảo hành chung hay kiểm tra điều kiện bảo hành "
    "của một sản phẩm cụ thể? Bạn có thể cho mình biết thương hiệu hoặc model sản phẩm nhé."
)
GREETING = (
    "Xin chào! Mình có thể giúp bạn tra cứu thông số, cách sử dụng, xử lý sự cố "
    "và chính sách bảo hành cho thiết bị gia dụng. Bạn cần hỗ trợ gì?"
)
OUT_OF_SCOPE = (
    "Câu hỏi này nằm ngoài phạm vi hỗ trợ của mình. "
    "Mình có thể giúp bạn về thiết bị gia dụng và chính sách bảo hành."
)


def preflight_answer(message: str, *, has_context: bool) -> str | None:
    normalized = unicodedata.normalize("NFC", message).casefold()
    words = "".join(
        " " if unicodedata.category(c).startswith("P") else c for c in normalized
    )
    query = " ".join(words.split())
    if query in {
        "xin chào",
        "chào bạn",
        "chào",
        "hello",
        "hi",
        "bạn có thể hỗ trợ tôi những vấn đề gì về thiết bị gia dụng",
        "xin chào bạn có thể hỗ trợ tôi những vấn đề gì về thiết bị gia dụng",
    }:
        return GREETING
    if not has_context and query in {
        "bảo hành",
        "bao hanh",
        "chính sách bảo hành",
        "điều kiện bảo hành",
        "những trường hợp không được bảo hành",
    }:
        return CLARIFY_WARRANTY
    if query in {
        "thời tiết hôm nay",
        "thời tiết hôm nay thế nào",
        "dự báo thời tiết hôm nay",
    }:
        return OUT_OF_SCOPE
    return None
