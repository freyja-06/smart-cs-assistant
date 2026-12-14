"""Layer 2A: weighted deterministic intent classifier with multi-intent support."""

import re

from app.services.orchestration.state import IntentType
from app.services.query_engine.entity_extractor import ExtractedEntities
from app.services.query_engine.input_processor import detect_unsafe_request
from app.services.query_engine.ood_patterns import (
    is_contextual_hard_ood,
    is_invariant_hard_ood,
    is_soft_ood,
)
from app.services.query_engine.query_normalizer import (
    compile_folded_regex,
    detect_query_category,
    fold_query_text,
)
from pydantic import BaseModel, Field

_GREETING_EXACT: frozenset[str] = frozenset(
    {
        "xin chào",
        "chào bạn",
        "chào",
        "hello",
        "hi",
        "hey",
        "chào shop",
        "chào ad",
        "cảm ơn",
        "cảm ơn bạn",
        "thank you",
        "thanks",
        "rất vui được gặp bạn",
        "bạn ơi",
    }
)

_DOC_ABOUT_ACTION_RE = re.compile(
    r"\b(?:tài\s+liệu|hướng\s+dẫn\s+cách|trong\s+tài\s+liệu\s+có)\b",
    re.IGNORECASE | re.UNICODE,
)
_NEGATED_ACTION_RE = re.compile(
    r"\b(?:không\s+muốn\s+(?:gặp\s+nhân\s+viên|tạo\s+ticket|gọi\s+kỹ\s+thuật)|"
    r"không\s+cần\s+chuyển|giải\s+thích\s+cụm\s+từ|đang\s+viết\s+tài\s+liệu|"
    r"có\s+cần\s+gọi\s+kỹ\s+thuật\s+không|"
    r"trong\s+ví\s+dụ\s+thôi|chỉ\s+là\s+ví\s+dụ)\b",
    re.IGNORECASE | re.UNICODE,
)
_ACTION_NON_REQUEST_GUARD_RE = re.compile(
    r"\b(?:"
    r"(?:không(?:\s+(?:cần|muốn|yêu\s+cầu|thực\s+hiện))?|"
    r"chưa(?:\s+(?:cần|muốn))?|khoan(?:\s+hãy)?|đừng)\s+"
    r"(?:tạo|lập|mở|gửi|chuyển|đặt\s+lịch|khiếu\s+nại|"
    r"gọi\s+lại|gọi\s+kỹ\s+thuật|gặp\s+nhân\s+viên|nhân\s+viên\s+gọi\s+lại)|"
    r"không\s+mở\s+phiếu|(?:đã\s+tạo\s+ticket|đã\s+mở\s+phiếu|"
    r"đã\s+gọi\s+lại|đã\s+đặt\s+lịch)|nếu\s+cần\s+thì\s+có\s+thể\s+gọi|"
    r"khi\s+nào\s+nên\s+chuyển|có\s+(?:nên|cần)\s+(?:tạo\s+ticket|"
    r"gọi\s+kỹ\s+thuật)|trong\s+ví\s+dụ|chỉ\s+là\s+ví\s+dụ|"
    r"trong\s+hướng\s+dẫn\s+có\s+câu|giải\s+thích\s+cụm\s+từ|"
    r"đang\s+viết\s+tài\s+liệu)\b",
    re.IGNORECASE | re.UNICODE,
)
_META_WRITING_OUT_OF_DOMAIN_RE = re.compile(
    r"\b(?:viết\s+email|sửa\s+câu\s+văn|phân\s+tích\s+câu|"
    r"về\s+mặt\s+ngữ\s+pháp|soạn\s+giúp\s+tôi\s+tin\s+nhắn)\b",
    re.IGNORECASE | re.UNICODE,
)
_NEGATED_ERROR_RE = re.compile(
    r"\b(?:không\s+báo\s+lỗi|đừng\s+tra\s+mã\s+lỗi)\b",
    re.IGNORECASE | re.UNICODE,
)
_QUOTED_TEXT_RE = re.compile(
    r"(?:“[^”]*”|‘[^’]*’|\"[^\"]*\"|'[^']*')",
    re.UNICODE,
)
_PUNCT_FOR_GREETING_RE = re.compile(r"[^\w\s]+", re.UNICODE)

_DOC_ABOUT_ACTION_RE_FOLDED = compile_folded_regex(_DOC_ABOUT_ACTION_RE)
_NEGATED_ACTION_RE_FOLDED = compile_folded_regex(_NEGATED_ACTION_RE)
_ACTION_NON_REQUEST_GUARD_RE_FOLDED = compile_folded_regex(_ACTION_NON_REQUEST_GUARD_RE)
_META_WRITING_OUT_OF_DOMAIN_RE_FOLDED = compile_folded_regex(
    _META_WRITING_OUT_OF_DOMAIN_RE
)
_NEGATED_ERROR_RE_FOLDED = compile_folded_regex(_NEGATED_ERROR_RE)

_FOLDED_GREETING_RE = re.compile(
    r"^(?:xin\s+chao|chao(?:\s+(?:ban|shop|ad|em|anh|chi))?|"
    r"hello|hi|hey|alo)(?:\s+(?:ban|shop|ad|nhe|nha|a|co\s+ai\s+o\s+do\s+khong|"
    r"minh\s+can\s+hoi(?:\s+chut)?|cho\s+minh\s+hoi(?:\s+chut)?"
    r"(?:\s+duoc\s+khong)?))*$",
    re.IGNORECASE,
)
_FOLDED_SOCIAL_OPENER_RE = re.compile(
    r"^(?:"
    r"(?:ad|shop|bot|ban|em|anh|chi)\s+oi"
    r"|(?:alo\s+)?co\s+(?:nhan\s+vien|ai)\s+(?:tu\s+van|ho\s+tro)(?:\s+khong)?"
    r"|(?:hello|hi|hey|alo)\s+(?:shop|ad|ban|em|anh|chi|bot)\s+(?:oi|a|nhe|nha)"
    r"|chao\s+buoi\s+(?:sang|chieu|toi)"
    r"|he\s+lo(?:\s+bot\s+oi)?"
    r"|minh\s+moi\s+vao(?:\s+chao\s+ban)?"
    r"|ban\s+oi\s+cho\s+hoi(?:\s+chut)?"
    r")(?:\s+(?:oi|a|nhe|nha|ban|shop|ad|em|anh|chi|bot))?$",
    re.IGNORECASE,
)
_FOLDED_THANKS_RE = re.compile(
    r"^(?:cam\s+on|thank\s+you|thanks)"
    r"(?:\s+(?:ban|shop|ad|em|anh|chi|nhieu|nhe|nha|a|da|rat|"
    r"chuc\s+mot\s+ngay\s+tot\s+lanh))*$",
    re.IGNORECASE,
)
_FOLDED_SMALLTALK_RE = re.compile(
    r"^(?:"
    r"(?:xin\s+chao|chao(?:\s+(?:ban|shop|ad|em|anh|chi|tro\s+ly|bot))?|"
    r"hello|hi|hey)\b.*?(?:ho\s+tro(?:\s+(?:toi|minh))?\s+(?:nhung\s+)?gi|"
    r"giup(?:\s+(?:toi|minh))?\s+(?:duoc\s+)?gi|"
    r"hoi\s+chut\s+ve\s+do\s+gia\s+dung|"
    r"cam\s+on(?:\s+ban)?(?:\s+(?:nhe|nha|nhieu|lam|roi))*|"
    r"chao(?:\s+(?:ban|shop))?).*"
    r"|(?:cam\s+on|thank\s+you|thanks)\b.*"
    r"|(?:ok\s+)?(?:bye|tam\s+biet|hen\s+gap\s+lai)\b.*"
    r"|ban\s+la\s+(?:ai|bot|tro\s+ly|nhan\s+vien)\b.*"
    r"|(?:chao(?:\s+(?:ban|shop|ad))?[\s,]*)?rat\s+vui\s+duoc\s+"
    r"(?:gap|tro\s+chuyen|noi\s+chuyen)(?:\s+cung\s+(?:tro\s+ly|ban|shop))?.*"
    r")$",
    re.IGNORECASE,
)
_SMALLTALK_DOMAIN_GUARD_RE = re.compile(
    r"\b(?:huong\s+dan|cach\s+(?:dung|su\s+dung|giat|ve\s+sinh|bat|tat|"
    r"ket\s+noi|chinh|dieu\s+chinh|nau|hap|nuong|lam\s+sach|thao|lap|"
    r"reset|chon|dat|cai)|sua(?:\s+chua)?|khac\s+phuc|kiem\s+tra|"
    r"loi|ma\s+loi|bao\s+hanh|thong\s+so|ky\s+thuat|ticket|phieu|"
    r"dat\s+lich|gia\s+ban|bao\s+nhieu\s+tien|khuyen\s+mai|may\s+giat|"
    r"dieu\s+hoa|may\s+lanh|tu\s+lanh|noi\s+chien|tivi|router|modem|wifi|loa|quat|"
    r"thiet\s+lap|cau\s+hinh|setup|"
    r"thoi\s+tiet|bai\s+tho|chung\s+khoan|lap\s+trinh|thuat\s+toan)\b",
    re.IGNORECASE,
)
_WARRANTY_POLICY_FRAME_RE = re.compile(
    r"\b(?:chính\s+sách\s+bảo\s+hành|quy\s+định\s+bảo\s+hành|"
    r"điều\s+kiện\s+bảo\s+hành|thời\s+hạn\s+bảo\s+hành|"
    r"chính\s+sách\s+chung|khuyết\s+tật|loại\s+trừ\s+trách\s+nhiệm)\b",
    re.IGNORECASE | re.UNICODE,
)
_PRODUCT_TYPE_RE = re.compile(
    r"\b(?:nồi\s+chiên|air\s*fryer|máy\s+giặt|điều\s+hòa|máy\s+lạnh|" r"dàn\s+lạnh)\b",
    re.IGNORECASE | re.UNICODE,
)
_ACCENTED_PRODUCT_TYPE_RE = re.compile(
    r"\bnồi\b",
    re.IGNORECASE | re.UNICODE,
)
_TECHNICAL_SIGNAL_RE = re.compile(
    r"\b(?:wi[-\s]?fi|remote|điều\s+khiển|lưới\s+lọc|khói|bong\s+tróc|"
    r"khóa\s+bảng\s+điều\s+khiển|đèn\s+báo|đèn\s+trạng\s+thái|đèn\s+nguồn|"
    r"áp\s+lực\s+nước|đổ\s+dầu|hiện\s+chữ|làm\s+mờ|"
    r"modem|wan|lan|ssid|firmware|mesh|cổng\s+mạng)\b",
    re.IGNORECASE | re.UNICODE,
)
_PROGRAMMING_RE = re.compile(
    r"\b(?:code|python|javascript|java|c\+\+)\b",
    re.IGNORECASE,
)
_COMMERCIAL_RE = re.compile(
    r"\b(?:giá\s+bán|bao\s+nhiêu\s+tiền|khuyến\s+mãi|giảm\s+giá|"
    r"mua\s+ở\s+đâu|địa\s+chỉ\s+trung\s+tâm)\b",
    re.IGNORECASE | re.UNICODE,
)
_WARRANTY_RIGHTS_RE = re.compile(
    r"\b(?:có\s+được\s+bảo\s+hành|có\s+được\s+đổi\s+mới|"
    r"có\s+được\s+đổi\s+trả|đổi\s+mới\s+không|đổi\s+trả\s+không)\b",
    re.IGNORECASE | re.UNICODE,
)
_CLEAR_MANUAL_ACTION_RE = re.compile(
    r"\b(?:cách\s+(?:giặt|vệ\s+sinh|xả\s+nước|bật|tắt|kết\s+nối|"
    r"chỉnh|điều\s+chỉnh|sử\s+dụng|dùng|nấu|hấp|nướng|làm\s+sạch|"
    r"tháo|lắp|reset|chọn|đặt|cài|thiết\s+lập|cấu\s+hình|đổi\s+mật\s+khẩu)|"
    r"hướng\s+dẫn|vệ\s+sinh|chế\s+độ|sử\s+dụng|cài\s+đặt|thiết\s+lập|"
    r"cấu\s+hình|setup|tháo|giữ\s+ấm|chỉnh\s+nhiệt\s+độ|"
    r"tiết\s+kiệm\s+điện)\b",
    re.IGNORECASE | re.UNICODE,
)
_WARRANTY_ISSUE_PHRASE_RE = re.compile(
    r"\b(?:lỗi\s+(?:của\s+)?(?:nhà\s+sản\s+xuất|nsx|nhà\s+chế\s+tạo|"
    r"linh\s+kiện(?:\s+nsx)?)|lỗi\s+kỹ\s+thuật|khuyết\s+tật)\b",
    re.IGNORECASE | re.UNICODE,
)
_WARRANTY_RETURN_CONTEXT_RE = re.compile(
    r"\b(?:đổi\s+trả|đổi\s+mới|bảo\s+hành|hoàn\s+tiền)\b",
    re.IGNORECASE | re.UNICODE,
)
_CROSS_DOC_MANUAL_SIGNAL_RE = re.compile(
    r"\b(?:dùng\s+lần\s+đầu|lần\s+đầu\s+sử\s+dụng|làm\s+nóng\s+trước|"
    r"khóa\s+trẻ\s+em|khóa\s+bảng\s+điều\s+khiển|bảo\s+quản|vệ\s+sinh|"
    r"cài\s+đặt|tháo\s+lắp|hướng\s+dẫn\s+sử\s+dụng|cách\s+dùng|"
    r"cách\s+sử\s+dụng)\b",
    re.IGNORECASE | re.UNICODE,
)
_CROSS_DOC_ISSUE_SIGNAL_RE = re.compile(
    r"\b(?:khói\s+trắng|khói\s+nhẹ|có\s+khói|mùi\s+lạ|tiếng\s+kêu|"
    r"rung\s+lắc|rò\s+nước|chảy\s+nước)\b",
    re.IGNORECASE | re.UNICODE,
)
_QUAT_DUNG_HOMOGRAPH_RE = re.compile(
    r"\bquạt\s+đứng\b",
    re.IGNORECASE | re.UNICODE,
)
_STRONG_TROUBLE_SIGNAL_RE = re.compile(
    r"\b(?:không\s+chạy|không\s+hoạt\s+động|dừng\s+đột\s+ngột|kêu|rung|"
    r"lạch\s+cạch|tự\s+tắt|tự\s+ngắt|không\s+lên\s+nguồn|mất\s+nguồn|"
    r"chảy\s+nước|rò\s+nước|không\s+xả|không\s+vắt|không\s+lạnh|"
    r"không\s+nóng|chập|rò\s+điện|mất\s+mạng|không\s+có\s+mạng|rớt\s+mạng|"
    r"mất\s+kết\s+nối|không\s+kết\s+nối\s+được|không\s+vào\s+được\s+mạng|"
    r"không\s+phát\s+wi[-\s]?fi|đèn\s+đỏ|đèn\s+cam)\b",
    re.IGNORECASE | re.UNICODE,
)
_LOI_HOMOGRAPH_RE = re.compile(
    r"\bquyền\s+lợi\b",
    re.IGNORECASE | re.UNICODE,
)
_ACCENTED_ERROR_MARKER_RE = re.compile(
    r"\b(?:lỗi|mã\s+lỗi|báo\s+lỗi|error\s+code)\b",
    re.IGNORECASE | re.UNICODE,
)
_ERROR_CODE_MARKER_RE = re.compile(
    r"\b(?:mã\s+lỗi|mã|error\s+code)\b",
    re.IGNORECASE | re.UNICODE,
)
_EXPLICIT_COMPARISON_MARKER_RE = re.compile(
    r"\b(?:so\s+sánh|so\s+kè|khác\s+nhau|khác\s+gì|khác\s+biệt|"
    r"nên\s+chọn|chọn\s+một\s+trong\s+hai|cái\s+nào\s+hơn|"
    r"mẫu\s+nào\s+phù\s+hợp\s+hơn|giữa\s+.+\s+và\s+|compare|versus)\b",
    re.IGNORECASE | re.UNICODE,
)
_WARRANTY_POLICY_FRAME_RE_FOLDED = compile_folded_regex(_WARRANTY_POLICY_FRAME_RE)
_PRODUCT_TYPE_RE_FOLDED = compile_folded_regex(_PRODUCT_TYPE_RE)
_TECHNICAL_SIGNAL_RE_FOLDED = compile_folded_regex(_TECHNICAL_SIGNAL_RE)
_PROGRAMMING_RE_FOLDED = compile_folded_regex(_PROGRAMMING_RE)
_COMMERCIAL_RE_FOLDED = compile_folded_regex(_COMMERCIAL_RE)
_WARRANTY_RIGHTS_RE_FOLDED = compile_folded_regex(_WARRANTY_RIGHTS_RE)
_CLEAR_MANUAL_ACTION_RE_FOLDED = compile_folded_regex(_CLEAR_MANUAL_ACTION_RE)
_WARRANTY_ISSUE_PHRASE_RE_FOLDED = compile_folded_regex(_WARRANTY_ISSUE_PHRASE_RE)
_WARRANTY_RETURN_CONTEXT_RE_FOLDED = compile_folded_regex(_WARRANTY_RETURN_CONTEXT_RE)
_CROSS_DOC_MANUAL_SIGNAL_RE_FOLDED = compile_folded_regex(_CROSS_DOC_MANUAL_SIGNAL_RE)
_CROSS_DOC_ISSUE_SIGNAL_RE_FOLDED = compile_folded_regex(_CROSS_DOC_ISSUE_SIGNAL_RE)
_LOI_HOMOGRAPH_RE_FOLDED = compile_folded_regex(_LOI_HOMOGRAPH_RE)
_ERROR_CODE_MARKER_RE_FOLDED = compile_folded_regex(_ERROR_CODE_MARKER_RE)
_EXPLICIT_COMPARISON_MARKER_RE_FOLDED = compile_folded_regex(
    _EXPLICIT_COMPARISON_MARKER_RE
)
_ACTION_ESCALATION_TARGET = (
    r"(?:nhân\s+viên|người\s+thật|tổng\s+đài(?:\s+viên)?|"
    r"kỹ\s+thuật(?:\s+viên)?|tư\s+vấn\s+viên|hỗ\s+trợ\s+viên|quản\s+lý|"
    r"bộ\s+phận(?:\s+(?:hỗ\s+trợ|bảo\s+hành|kỹ\s+thuật|cskh|"
    r"chăm\s+sóc\s+khách\s+hàng))?|trung\s+tâm(?:\s+bảo\s+hành)?|"
    r"phiếu(?:\s+(?:hỗ\s+trợ|bảo\s+hành|bảo\s+trì|sửa\s+chữa))?|ticket)"
)

_INTENT_RULES: dict[IntentType, tuple[tuple[re.Pattern[str], float], ...]] = {
    IntentType.ACTION_REQUEST: (
        (
            re.compile(
                r"\b(?:tạo\s+(?:giúp\s+(?:tôi|mình|em|anh|chị)\s+)?"
                r"(?:một\s+)?(?:ticket|phiếu|yêu\s+cầu)|"
                r"lập\s+(?:giúp\s+(?:tôi|mình)\s+)?(?:một\s+)?"
                r"(?:ticket|phiếu|yêu\s+cầu(?:\s+(?:hỗ\s+trợ|bảo\s+hành|sửa\s+chữa))?)|"
                r"đăng\s+ký\s+(?:giúp\s+tôi\s+)?(?:một\s+)?(?:lịch|kỹ\s+thuật\s+viên|sửa\s+chữa|yêu\s+cầu)|"
                r"nhờ\s+(?:kỹ\s+thuật|trung\s+tâm|nhân\s+viên)|"
                rf"(?<!di\s)chuyển\s+(?:giúp\s+(?:tôi|mình)\s+)?"
                rf"(?:(?:tôi|mình|máy|cuộc\s+(?:trò\s+chuyện|trao\s+đổi)|"
                rf"trường\s+hợp|yêu\s+cầu|vấn\s+đề)(?:\s+này)?\s+)?"
                rf"(?:(?:sang|cho|đến|tới|qua)\s+)?{_ACTION_ESCALATION_TARGET}|"
                r"(?<!di\s)chuyển\s+(?:cuộc\s+(?:trò\s+chuyện|trao\s+đổi)|"
                r"trường\s+hợp(?:\s+này)?|yêu\s+cầu(?:\s+này)?)|"
                r"báo\s+sự\s+cố\s+với\s+trung\s+tâm|yêu\s+cầu\s+hỗ\s+trợ\s+tại\s+nhà|"
                r"hỗ\s+trợ\s+trực\s+tiếp\s+từ\s+nhân\s+viên|kỹ\s+thuật\s+đến\s+kiểm\s+tra|"
                r"người\s+thật\s+tư\s+vấn|sắp\s+xếp\s+người\s+đến\s+kiểm\s+tra|"
                r"tạo\s+(?:phiếu|ticket|yêu\s+cầu\s+hỗ\s+trợ|yêu\s+cầu\s+bảo\s+hành)|"
                r"mở\s+(?:ticket|phiếu(?:\s+bảo\s+trì|\s+hỗ\s+trợ|\s+sửa\s+chữa)?)|"
                r"mở\s+(?:một\s+)?ticket|mở\s+phiếu\s+tiếp\s+nhận|"
                r"mở\s+yêu\s+cầu\s+(?:bảo\s+trì|sửa\s+chữa|hỗ\s+trợ|bảo\s+hành)|"
                r"tiếp\s+nhận\s+yêu\s+cầu\s+sửa\s+chữa|"
                r"gửi\s+yêu\s+cầu\s+(?:hỗ\s+trợ|kỹ\s+thuật|sửa\s+chữa)|"
                r"yêu\s+cầu\s+kỹ\s+thuật|"
                r"yêu\s+cầu\s+kiểm\s+tra\s+thiết\s+bị\s+tại\s+nhà|"
                r"yêu\s+cầu\s+hỗ\s+trợ\s+trực\s+tiếp|xin\s+nhân\s+viên\s+phụ\s+trách|đổi\s+lịch|"
                r"báo\s+sự\s+cố\s+thiết\s+bị|phiếu\s+bảo\s+trì|"
                r"(?:đăng\s+ký|đặt|xin|tạo)\s+(?:lịch(?:\s+hẹn|\s+bảo\s+trì|\s+bảo\s+hành|"
                r"\s+kỹ\s+thuật|\s+để\s+kỹ\s+thuật\s+viên)?|"
                r"một\s+yêu\s+cầu\s+dịch\s+vụ|"
                r"yêu\s+cầu\s+(?:bảo\s+hành|hỗ\s+trợ|dịch\s+vụ))|"
                r"muốn\s+yêu\s+cầu\s+(?:bảo\s+hành|hỗ\s+trợ|dịch\s+vụ|"
                r"sửa(?:\s+chữa)?|kiểm\s+tra|bảo\s+trì)|"
                r"khiếu\s+nại(?:\s+(?:về\s+)?dịch\s+vụ)?|"
                r"nói\s+chuyện\s+với\s+nhân\s+viên|"
                r"kết\s+nối\s+(?:tôi\s+)?với\s+(?:tổng\s+đài\s+viên|nhân\s+viên|kỹ\s+thuật)|"
                r"gặp\s+(?:nhân\s+viên|kỹ\s+thuật|người\s+thật)|"
                r"(?:được\s+)?gọi\s+lại|"
                r"(?:nhờ\s+)?(?:người\s+phụ\s+trách|"
                r"bộ\s+phận\s+(?:bảo\s+hành|kỹ\s+thuật)|"
                r"nhân\s+viên(?:\s+bảo\s+hành|\s+kỹ\s+thuật)?|kỹ\s+thuật\s+viên)"
                r"\s+(?:liên\s+hệ|gọi\s+lại|hỗ\s+trợ)|"
                r"sắp\s+xếp\s+người\s+đến\s+nhà|nhân\s+viên\s+đến\s+kiểm\s+tra|"
                r"(?:gặp|cần)\s+(?:nhân\s+viên|người\s+thật)|"
                r"không\s+muốn\s+trao\s+đổi\s+với\s+chatbot|"
                r"(?:nhân\s+viên|kỹ\s+thuật\s+viên|bên\s+kỹ\s+thuật|"
                r"bộ\s+phận\s+chăm\s+sóc\s+khách\s+hàng)\s+"
                r"(?:gọi\s+lại|liên\s+hệ|hỗ\s+trợ)|"
                r"gọi\s+(?:lại\s+)?cho\s+tôi|"
                r"liên\s+hệ\s+(?:kỹ\s+thuật\s+viên|trung\s+tâm\s+dịch\s+vụ)|"
                r"create\s+ticket)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.97,
        ),
    ),
    IntentType.OUT_OF_DOMAIN: (
        (
            re.compile(
                r"\b(?:giá\s+bán|bao\s+nhiêu\s+tiền|khuyến\s+mãi|giảm\s+giá|"
                r"mua\s+ở\s+đâu|địa\s+chỉ\s+trung\s+tâm|trung\s+tâm\s+bảo\s+hành\s+gần|"
                r"thời\s+tiết|chứng\s+khoán|"
                r"bài\s+thơ|định\s+luật|đạo\s+hàm|tích\s+phân|bóng\s+đá|"
                r"lịch\s+sử\s+(?:thế\s+giới|việt\s+nam|loài\s+người|chiến\s+tranh|"
                r"các\s+triều\s+đại|nhân\s+loại)|"
                r"giá\s+vàng|tỷ\s+giá|du\s+lịch|nấu\s+ăn|nấu\s+phở|"
                r"công\s+thức\s+(?:nấu|chế\s+biến|món)|quốc\s+gia|chiến\s+tranh|"
                r"lập\s+trình|thuật\s+toán|world\s+cup|thể\s+thao)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.90,
        ),
    ),
    IntentType.WARRANTY: (
        (
            re.compile(
                r"\b(?:bảo\s+hành|chính\s+sách\s+bảo\s+hành|ttbh|"
                r"trung\s+tâm\s+bảo\s+hành|khbhđt|bảo\s+hành\s+điện\s+tử|"
                r"đổi\s+mới|đổi\s+trả|hoàn\s+tiền|phí\s+đổi|phí\s+trả|"
                r"thời\s+hạn\s+bảo\s+hành|warranty)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.94,
        ),
    ),
    IntentType.COMPARISON: (
        (
            re.compile(
                r"\b(?:so\s+sánh|so\s+kè|khác\s+nhau|khác\s+gì|khác\s+biệt|"
                r"nên\s+chọn|chọn\s+một\s+trong\s+hai|cái\s+nào\s+hơn|"
                r"mẫu\s+nào\s+phù\s+hợp\s+hơn|giữa\s+.+\s+và\s+|compare|versus|vs\.?)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.90,
        ),
    ),
    IntentType.ERROR_CODE_LOOKUP: (
        (
            re.compile(
                r"\b(?:mã\s+lỗi|báo\s+lỗi|lỗi|error\s+code)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.85,
        ),
    ),
    IntentType.TROUBLESHOOTING: (
        (
            re.compile(
                r"\b(?:chạy\s+liên\s+tục\s+không\s+ngắt|màn\s+hình\s+không\s+hiển\s+thị|"
                r"phát\s+ra\s+khói|bốc\s+khói|không\s+cấp\s+nước|"
                r"không\s+chạy|không\s+hoạt\s+động|không\s+xả|không\s+lạnh|"
                r"không\s+lên\s+nguồn|mất\s+nguồn|không\s+nóng|không\s+làm\s+mát|"
                r"làm\s+lạnh\s+yếu|không\s+vắt|không\s+nhận\s+điều\s+khiển|"
                r"mùi\s+khét|nóng\s+bất\s+thường|tiếng\s+bíp|lạch\s+cạch|rung\s+mạnh|"
                r"dừng\s+đột\s+ngột|chạy\s+yếu|tái\s+diễn|"
                r"vẫn\s+còn\s+(?:lỗi|bị|tình\s+trạng|hiện\s+tượng|sự\s+cố|"
                r"hỏng|chảy|rò|kêu|rung|nước|khói)|vẫn\s+vậy|"
                r"lại\s+xuất\s+hiện|tình\s+trạng\s+(?:cũ|này)|như\s+lần\s+trước|"
                r"cách\s+cũ|xử\s+lý\s+(?:tiếp|sao|thế\s+nào)|"
                r"kiểm\s+tra\s+(?:gì\s+trước|bộ\s+phận\s+nào)|bước\s+tiếp\s+theo|"
                r"hoạt\s+động\s+lại|mã\s+đó\s+có\s+nghiêm\s+trọng|"
                r"có\s+cần\s+gọi\s+kỹ\s+thuật\s+không|"
                r"rò\s+nước|chảy\s+nước|kêu\s+to|rung\s+lắc|tiếng\s+ồn|tiếng\s+nước|"
                r"phun\s+sương|quạt\s+dừng|xử\s+lý\s+sự\s+cố|khắc\s+phục|sự\s+cố|"
                r"bị\s+gì|nguyên\s+nhân|tự\s+ngắt|tự\s+tắt|lúc\s+chạy\s+lúc\s+không|"
                r"tiếng\s+kêu\s+lạ|không\s+phản\s+hồi|vẫn\s+không\s+(?:thay\s+đổi|được)|"
                r"do\s+nguồn\s+điện|nhấp\s+nháy(?:\s+đèn)?|bị\s+lỗi\s+đó|"
                r"sửa\s+(?:lỗi|thế\s+nào)|giờ\s+xử\s+lý\s+sao|màn\s+hình\s+bị\s+mờ|"
                r"mất\s+mạng|không\s+có\s+mạng|rớt\s+mạng|mất\s+kết\s+nối|"
                r"không\s+kết\s+nối\s+được|không\s+vào\s+được\s+mạng|"
                r"không\s+phát\s+wi[-\s]?fi|đèn\s+đỏ|đèn\s+cam|mạng\s+chậm)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.86,
        ),
    ),
    IntentType.MANUAL_USAGE: (
        (
            re.compile(
                r"\b(?:hướng\s+dẫn|cách\s+dùng|cách\s+sử\s+dụng|"
                r"cách\s+(?:giặt|vệ\s+sinh|xả\s+nước|bật|tắt|kết\s+nối|chỉnh|"
                r"điều\s+chỉnh|nấu|hấp|nướng|làm\s+sạch|tháo|lắp|reset|chọn|đặt|cài)|"
                r"vệ\s+sinh|chế\s+độ|nướng|(?<!nồi\s)chiên|làm\s+sữa\s+chua|"
                r"thời\s+gian\s+nấu|giữ\s+ấm|cài\s+đặt|sử\s+dụng|thao\s+tác|tháo|khay|"
                r"hẹn\s+giờ|reset|lắp\s+đặt|manual|sách\s+hướng\s+dẫn|"
                r"thiết\s+lập|cấu\s+hình|setup|config|đổi\s+mật\s+khẩu|"
                r"cập\s+nhật\s+firmware|"
                r"kết\s+nối\s+(?:wi[-\s]?fi|mạng|internet|modem|router|app|ứng\s+dụng)|"
                r"chỉnh\s+nhiệt\s+độ|tiết\s+kiệm\s+điện)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.84,
        ),
    ),
    IntentType.SPECIFICATION: (
        (
            re.compile(
                r"\b(?:thông\s+số|dung\s+tích|công\s+suất|kích\s+thước|trọng\s+lượng|"
                r"khối\s+lượng|điện\s+áp|dòng\s+điện|môi\s+chất\s+lạnh|btu|"
                r"catalogue|catalog|tối\s+đa\s+bao\s+nhiêu|gram|kg|lít|watt)\b",
                re.IGNORECASE | re.UNICODE,
            ),
            0.85,
        ),
    ),
}

_FOLDED_INTENT_RULES: dict[IntentType, tuple[tuple[re.Pattern[str], float], ...]] = {
    intent_type: tuple(
        (compile_folded_regex(pattern), weight) for pattern, weight in rules
    )
    for intent_type, rules in _INTENT_RULES.items()
}


class IntentClassificationResult(BaseModel):
    intent: IntentType
    secondary_intents: list[IntentType] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


def _matches_guard(
    accented_pattern: re.Pattern[str],
    folded_pattern: re.Pattern[str],
    normalized_query: str,
    folded_query: str,
) -> bool:
    return bool(
        accented_pattern.search(normalized_query) or folded_pattern.search(folded_query)
    )


def classify_intent(  # noqa: C901
    normalized_query: str,
    extracted_entities: ExtractedEntities,
) -> IntentClassificationResult:
    """Classify primary intent, secondary intents, and calibrated confidence."""
    folded_query = fold_query_text(normalized_query)
    lowered = normalized_query.casefold().strip(" ?!.,;:")
    folded_lowered = folded_query.casefold()
    greeting_text = " ".join(
        _PUNCT_FOR_GREETING_RE.sub(" ", folded_query.casefold()).split()
    )
    has_product_signal = bool(
        extracted_entities.brands
        or extracted_entities.models
        or extracted_entities.error_codes
    )

    if lowered in _GREETING_EXACT and not has_product_signal:
        return IntentClassificationResult(intent=IntentType.GREETING, confidence=0.98)
    if (
        not has_product_signal
        and len(greeting_text.split()) <= 16
        and not _SMALLTALK_DOMAIN_GUARD_RE.search(greeting_text)
        and (
            _FOLDED_GREETING_RE.match(greeting_text)
            or _FOLDED_SOCIAL_OPENER_RE.match(greeting_text)
            or _FOLDED_THANKS_RE.match(greeting_text)
            or _FOLDED_SMALLTALK_RE.match(greeting_text)
        )
    ):
        return IntentClassificationResult(intent=IntentType.GREETING, confidence=0.98)

    rule_text = _QUOTED_TEXT_RE.sub(" ", normalized_query)
    folded_rule_text = _QUOTED_TEXT_RE.sub(" ", folded_query)
    scores: dict[IntentType, float] = {}
    for intent_type, rules in _INTENT_RULES.items():
        best = 0.0
        for pattern, weight in rules:
            if pattern.search(rule_text):
                best = max(best, weight)
        for folded_pattern, weight in _FOLDED_INTENT_RULES[intent_type]:
            if folded_pattern.search(folded_rule_text):
                best = max(best, weight)
        if best > 0.0:
            scores[intent_type] = best

    doc_about_action = _matches_guard(
        _DOC_ABOUT_ACTION_RE,
        _DOC_ABOUT_ACTION_RE_FOLDED,
        normalized_query,
        folded_query,
    )
    negated_action = _matches_guard(
        _NEGATED_ACTION_RE,
        _NEGATED_ACTION_RE_FOLDED,
        normalized_query,
        folded_query,
    )
    if doc_about_action or negated_action:
        scores.pop(IntentType.ACTION_REQUEST, None)
        if doc_about_action:
            scores[IntentType.MANUAL_USAGE] = max(
                scores.get(IntentType.MANUAL_USAGE, 0.0), 0.90
            )

    if _matches_guard(
        _ACTION_NON_REQUEST_GUARD_RE,
        _ACTION_NON_REQUEST_GUARD_RE_FOLDED,
        normalized_query,
        folded_query,
    ):
        scores.pop(IntentType.ACTION_REQUEST, None)
    if _matches_guard(
        _META_WRITING_OUT_OF_DOMAIN_RE,
        _META_WRITING_OUT_OF_DOMAIN_RE_FOLDED,
        normalized_query,
        folded_query,
    ):
        scores.pop(IntentType.ACTION_REQUEST, None)
        scores[IntentType.OUT_OF_DOMAIN] = 0.95

    if (
        _matches_guard(
            _NEGATED_ERROR_RE,
            _NEGATED_ERROR_RE_FOLDED,
            normalized_query,
            folded_query,
        )
        and not extracted_entities.error_codes
    ):
        scores.pop(IntentType.ERROR_CODE_LOOKUP, None)

    if extracted_entities.error_codes:
        scores[IntentType.ERROR_CODE_LOOKUP] = max(
            scores.get(IntentType.ERROR_CODE_LOOKUP, 0.0), 0.96
        )

    if (
        IntentType.COMPARISON in scores
        and len(extracted_entities.models) < 2
        and len(extracted_entities.brands) < 2
        and (
            len(extracted_entities.error_codes) >= 2
            or (
                any(code.casefold() == "vs" for code in extracted_entities.error_codes)
                and not _matches_guard(
                    _EXPLICIT_COMPARISON_MARKER_RE,
                    _EXPLICIT_COMPARISON_MARKER_RE_FOLDED,
                    normalized_query,
                    folded_query,
                )
            )
        )
    ):
        scores.pop(IntentType.COMPARISON, None)

    has_product_type = bool(
        _PRODUCT_TYPE_RE.search(rule_text)
        or _PRODUCT_TYPE_RE_FOLDED.search(folded_rule_text)
        or _ACCENTED_PRODUCT_TYPE_RE.search(rule_text)
        or detect_query_category(rule_text) is not None
    )
    has_technical_signal = bool(
        _TECHNICAL_SIGNAL_RE.search(rule_text)
        or _TECHNICAL_SIGNAL_RE_FOLDED.search(folded_rule_text)
    )
    has_manual_operation_signal = bool(
        re.search(
            r"\b(?:đổ\s+dầu|áp\s+lực\s+nước|khóa\s+bảng\s+điều\s+khiển)\b",
            rule_text,
            re.I,
        )
        or re.search(
            r"\b(?:do\s+dau|ap\s+luc\s+nuoc|khoa\s+bang\s+dieu\s+khien)\b",
            folded_rule_text,
            re.I,
        )
    )
    has_issue_word = bool(
        re.search(
            r"\b(?:bị|lỗi|sự\s+cố|báo|hỏng|khắc\s+phục|"
            r"không\s+(?:kết\s+nối|nhận|chạy|hoạt\s+động))\b",
            rule_text,
            re.I,
        )
        or re.search(
            r"\b(?:bi|loi|su\s+co|bao|hong|khac\s+phuc)\b",
            folded_rule_text,
            re.I,
        )
    )
    if has_manual_operation_signal:
        scores[IntentType.MANUAL_USAGE] = max(
            scores.get(IntentType.MANUAL_USAGE, 0.0), 0.88
        )
    elif has_technical_signal and has_issue_word:
        scores[IntentType.TROUBLESHOOTING] = max(
            scores.get(IntentType.TROUBLESHOOTING, 0.0), 0.86
        )
    elif has_product_type and not scores:
        scores[IntentType.MANUAL_USAGE] = 0.80
    elif has_technical_signal:
        scores[IntentType.MANUAL_USAGE] = max(
            scores.get(IntentType.MANUAL_USAGE, 0.0), 0.84
        )
    if has_product_type and not scores:
        scores[IntentType.MANUAL_USAGE] = 0.80

    if is_invariant_hard_ood(rule_text) or is_invariant_hard_ood(folded_rule_text):
        return IntentClassificationResult(
            intent=IntentType.OUT_OF_DOMAIN, confidence=0.99
        )
    if not (has_product_signal or has_product_type) and (
        is_contextual_hard_ood(rule_text) or is_contextual_hard_ood(folded_rule_text)
    ):
        return IntentClassificationResult(
            intent=IntentType.OUT_OF_DOMAIN, confidence=0.99
        )
    if detect_unsafe_request(rule_text)[0]:
        return IntentClassificationResult(
            intent=IntentType.OUT_OF_DOMAIN, confidence=0.99
        )

    if _PROGRAMMING_RE.search(rule_text) or _PROGRAMMING_RE_FOLDED.search(
        folded_rule_text
    ):
        scores[IntentType.OUT_OF_DOMAIN] = 0.95
    if _COMMERCIAL_RE.search(rule_text) or _COMMERCIAL_RE_FOLDED.search(
        folded_rule_text
    ):
        scores[IntentType.OUT_OF_DOMAIN] = 0.95

    if (
        IntentType.WARRANTY in scores
        and not extracted_entities.error_codes
        and _matches_guard(
            _WARRANTY_ISSUE_PHRASE_RE,
            _WARRANTY_ISSUE_PHRASE_RE_FOLDED,
            normalized_query,
            folded_query,
        )
    ):
        scores.pop(IntentType.ERROR_CODE_LOOKUP, None)

    if (
        IntentType.ERROR_CODE_LOOKUP in scores
        and IntentType.TROUBLESHOOTING in scores
        and not extracted_entities.error_codes
        and not _matches_guard(
            _ERROR_CODE_MARKER_RE,
            _ERROR_CODE_MARKER_RE_FOLDED,
            normalized_query,
            folded_query,
        )
    ):
        scores.pop(IntentType.ERROR_CODE_LOOKUP, None)

    if (
        IntentType.WARRANTY in scores
        and IntentType.MANUAL_USAGE in scores
        and _matches_guard(
            _WARRANTY_POLICY_FRAME_RE,
            _WARRANTY_POLICY_FRAME_RE_FOLDED,
            normalized_query,
            folded_query,
        )
        and not _matches_guard(
            _CLEAR_MANUAL_ACTION_RE,
            _CLEAR_MANUAL_ACTION_RE_FOLDED,
            normalized_query,
            folded_query,
        )
    ):
        scores.pop(IntentType.MANUAL_USAGE, None)

    warranty_rights = _matches_guard(
        _WARRANTY_RIGHTS_RE,
        _WARRANTY_RIGHTS_RE_FOLDED,
        normalized_query,
        folded_query,
    )
    if (
        IntentType.WARRANTY in scores
        and not extracted_entities.error_codes
        and (
            warranty_rights
            or _matches_guard(
                _WARRANTY_POLICY_FRAME_RE,
                _WARRANTY_POLICY_FRAME_RE_FOLDED,
                normalized_query,
                folded_query,
            )
        )
    ):
        scores.pop(IntentType.ERROR_CODE_LOOKUP, None)
        scores.pop(IntentType.TROUBLESHOOTING, None)

    if (
        IntentType.OUT_OF_DOMAIN in scores
        and (has_product_signal or has_product_type)
        and re.search(r"\b(?:du\s+lịch|thời\s+tiết)\b", rule_text, re.I)
        and not (_PROGRAMMING_RE.search(rule_text) or _COMMERCIAL_RE.search(rule_text))
    ):
        scores.pop(IntentType.OUT_OF_DOMAIN, None)

    if (
        IntentType.OUT_OF_DOMAIN in scores
        and (has_product_signal or has_product_type)
        and not (
            _PROGRAMMING_RE.search(rule_text)
            or _PROGRAMMING_RE_FOLDED.search(folded_rule_text)
            or _COMMERCIAL_RE.search(rule_text)
            or _COMMERCIAL_RE_FOLDED.search(folded_rule_text)
        )
    ):
        scores.pop(IntentType.OUT_OF_DOMAIN, None)

    if IntentType.OUT_OF_DOMAIN in scores and is_soft_ood(folded_rule_text):
        if IntentType.WARRANTY in scores and _matches_guard(
            _WARRANTY_RETURN_CONTEXT_RE,
            _WARRANTY_RETURN_CONTEXT_RE_FOLDED,
            rule_text,
            folded_rule_text,
        ):
            scores.pop(IntentType.OUT_OF_DOMAIN, None)

    if (
        _LOI_HOMOGRAPH_RE.search(rule_text)
        and not _ACCENTED_ERROR_MARKER_RE.search(rule_text)
        and not extracted_entities.error_codes
    ):
        scores.pop(IntentType.ERROR_CODE_LOOKUP, None)
    if (
        _WARRANTY_POLICY_FRAME_RE.search(rule_text)
        and not extracted_entities.error_codes
        and not _ACCENTED_ERROR_MARKER_RE.search(rule_text)
    ):
        scores[IntentType.WARRANTY] = max(scores.get(IntentType.WARRANTY, 0), 0.94)
    if (
        not extracted_entities.error_codes
        and _matches_guard(
            _WARRANTY_ISSUE_PHRASE_RE,
            _WARRANTY_ISSUE_PHRASE_RE_FOLDED,
            rule_text,
            folded_rule_text,
        )
        and re.search(
            r"\b(?:miễn\s+phí|mien\s+phi|đổi\s+trả|doi\s+tra|bảo\s+hành|bao\s+hanh)\b",
            folded_rule_text,
            re.I,
        )
    ):
        scores[IntentType.WARRANTY] = 0.94
    if IntentType.WARRANTY in scores:
        if _QUAT_DUNG_HOMOGRAPH_RE.search(
            rule_text
        ) and not _STRONG_TROUBLE_SIGNAL_RE.search(rule_text):
            scores.pop(IntentType.TROUBLESHOOTING, None)
        if (
            _matches_guard(
                _WARRANTY_ISSUE_PHRASE_RE,
                _WARRANTY_ISSUE_PHRASE_RE_FOLDED,
                rule_text,
                folded_rule_text,
            )
            and not extracted_entities.error_codes
        ):
            scores.pop(IntentType.ERROR_CODE_LOOKUP, None)
            scores.pop(IntentType.TROUBLESHOOTING, None)
        if _matches_guard(
            _CROSS_DOC_MANUAL_SIGNAL_RE,
            _CROSS_DOC_MANUAL_SIGNAL_RE_FOLDED,
            rule_text,
            folded_rule_text,
        ):
            scores[IntentType.MANUAL_USAGE] = max(
                scores.get(IntentType.MANUAL_USAGE, 0), 0.84
            )
        if _matches_guard(
            _CROSS_DOC_ISSUE_SIGNAL_RE,
            _CROSS_DOC_ISSUE_SIGNAL_RE_FOLDED,
            rule_text,
            folded_rule_text,
        ):
            scores[IntentType.TROUBLESHOOTING] = max(
                scores.get(IntentType.TROUBLESHOOTING, 0), 0.86
            )
    if not scores and has_product_type:
        scores[IntentType.MANUAL_USAGE] = 0.80

    if len(extracted_entities.models) >= 2 or len(extracted_entities.brands) >= 2:
        if IntentType.COMPARISON in scores:
            scores[IntentType.COMPARISON] = max(scores[IntentType.COMPARISON], 0.95)
        else:
            accented_keywords = (
                "và",
                "giữa",
                "hay",
                "hơn",
                "khác",
                "phù hợp",
                "tối đa",
                "bao lâu",
            )
            folded_keywords = (
                "va",
                "giua",
                "hon",
                "khac",
                "phu hop",
                "toi da",
                "bao lau",
            )
            if any(kw in lowered for kw in accented_keywords) or any(
                kw in folded_lowered for kw in folded_keywords
            ):
                scores[IntentType.COMPARISON] = 0.88

    if not scores:
        if has_product_signal:
            return IntentClassificationResult(
                intent=IntentType.MANUAL_USAGE, confidence=0.60
            )
        return IntentClassificationResult(intent=IntentType.UNKNOWN, confidence=0.35)

    priority = [
        IntentType.ACTION_REQUEST,
        IntentType.ERROR_CODE_LOOKUP,
        IntentType.COMPARISON,
        IntentType.WARRANTY,
        IntentType.TROUBLESHOOTING,
        IntentType.MANUAL_USAGE,
        IntentType.SPECIFICATION,
        IntentType.OUT_OF_DOMAIN,
    ]
    ranked = sorted(
        scores.items(),
        key=lambda item: (
            -item[1],
            priority.index(item[0]) if item[0] in priority else 99,
        ),
    )

    primary_intent, primary_score = ranked[0]
    secondary = [
        intent_type
        for intent_type, score in ranked[1:]
        if score >= 0.80
        and intent_type not in {IntentType.OUT_OF_DOMAIN, IntentType.GREETING}
    ]
    return IntentClassificationResult(
        intent=primary_intent,
        secondary_intents=secondary,
        confidence=round(primary_score, 4),
    )
