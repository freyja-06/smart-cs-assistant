"""Deterministic, zero-LLM response templates for non-retrieval strategies."""

from app.services.orchestration.state import QueryState, QueryStrategy

_SCOPE = (
    "tra cứu hướng dẫn sử dụng, mã lỗi, thông số kỹ thuật, chính sách bảo hành "
    "và tạo phiếu hỗ trợ"
)


def _canonical(state: QueryState, entity_type: str) -> list[str]:
    values: list[str] = []
    for item in state.resolved_entities:
        if (
            item.entity_type == entity_type
            and item.is_confirmed
            and item.canonical_value
            and item.canonical_value not in values
        ):
            values.append(item.canonical_value)
    return values


def _scope_text(state: QueryState) -> str:
    parts = [
        *_canonical(state, "brand"),
        *_canonical(state, "product_model"),
    ]
    errors = _canonical(state, "error_code")
    if errors:
        parts.append("mã lỗi " + ", ".join(errors))
    return " / ".join(parts)


def _invalid_response(state: QueryState) -> str:
    if state.input_status == "empty":
        return (
            "Bạn chưa nhập câu hỏi. Vui lòng nhập câu hỏi cụ thể về thiết bị, "
            "mã lỗi hoặc chính sách bảo hành để mình hỗ trợ."
        )
    if state.input_status == "too_long":
        return (
            "Câu hỏi quá dài. Vui lòng rút gọn câu hỏi xuống dưới 10.000 ký tự "
            "và chỉ giữ lại thông tin cần thiết về thiết bị hoặc sự cố."
        )
    return (
        "Câu hỏi chưa hợp lệ. Vui lòng nhập lại câu hỏi bằng văn bản rõ ràng "
        "về thiết bị, mã lỗi hoặc chính sách bảo hành."
    )


def _safe_response() -> str:
    return (
        "Mình không thể hỗ trợ yêu cầu này. Mình chỉ trả lời các câu hỏi kỹ thuật "
        "và bảo hành thiết bị gia dụng dựa trên tài liệu chính thức, đồng thời "
        "không thực hiện yêu cầu bỏ qua quy tắc an toàn hoặc truy xuất dữ liệu "
        "nội bộ. Bạn có thể hỏi lại về hướng dẫn sử dụng, mã lỗi hoặc bảo hành."
    )


def _direct_response(state: QueryState) -> str:
    folded = state.normalized_query.casefold()
    if any(word in folded for word in ("cảm ơn", "cam on", "thank")):
        return "Rất vui được hỗ trợ bạn. Nếu cần tra cứu thêm, bạn cứ gửi câu hỏi nhé."
    if any(word in folded for word in ("tạm biệt", "tam biet", "bye")):
        return "Chào bạn, hẹn gặp lại. Mình luôn sẵn sàng hỗ trợ kỹ thuật khi bạn cần."
    return (
        "Xin chào, mình là trợ lý Smart CS Assistant. Mình có thể hỗ trợ "
        f"{_SCOPE}. Bạn đang cần tra cứu thiết bị hay mã lỗi nào?"
    )


def _ood_response() -> str:
    return (
        "Câu hỏi này nằm ngoài phạm vi hỗ trợ kỹ thuật và bảo hành thiết bị gia dụng "
        "của mình. Bạn vui lòng hỏi lại về hướng dẫn sử dụng, mã lỗi, thông số kỹ thuật "
        "hoặc chính sách bảo hành của thiết bị."
    )


def _clarification_response(state: QueryState) -> str:
    reason = (state.clarification_reason or "").casefold()
    if state.clarification_candidates:
        bullets = "\n".join(f"- {value}" for value in state.clarification_candidates)
        return (
            "Mình cần xác nhận đúng hãng/model trước khi tra cứu để tránh lẫn tài liệu. "
            "Bạn chọn một trong các ứng viên sau:\n\n"
            f"{bullets}\n\n"
            "Nếu không có ứng viên đúng, bạn gửi giúp mình mã model in trên nhãn máy."
        )
    if reason == "ambiguous_history_models":
        return (
            "Lịch sử hội thoại có nhiều model khác nhau nên mình chưa thể xác định "
            "thiết bị đang được hỏi. Bạn vui lòng nêu rõ hãng và mã model cần tra cứu."
        )
    if reason in {
        "missing_product_scope_no_history",
        "orphan_reference_without_history",
    }:
        return (
            "Mình chưa xác định được thiết bị bạn đang nói tới. Bạn vui lòng cung cấp "
            "hãng, mã model hoặc mô tả sự cố cụ thể để mình tra đúng tài liệu."
        )
    return (
        "Mình cần thêm thông tin để hỗ trợ chính xác. Bạn vui lòng cung cấp hãng, "
        "mã model và mã lỗi (nếu có)."
    )


def _action_response(state: QueryState) -> str:
    scope = _scope_text(state)
    subject = f" cho {scope}" if scope else ""
    return (
        "Mình đã chuẩn bị đề xuất tạo phiếu hỗ trợ kỹ thuật"
        f"{subject}. Vui lòng kiểm tra thông tin và bấm nút **Xác nhận tạo phiếu** "
        "trên giao diện để hoàn tất. Mình chưa tạo phiếu cho tới khi bạn xác nhận."
    )


_CATEGORY_LABELS_VI: dict[str, str] = {
    "washing_machine": "máy giặt",
    "air_conditioner": "điều hòa",
    "fryer": "nồi chiên không dầu",
    "network_device": "thiết bị mạng / router",
    "refrigerator": "tủ lạnh",
    "television": "tivi",
    "microwave": "lò vi sóng",
    "induction_cooker": "bếp từ",
    "dishwasher": "máy rửa bát",
    "water_purifier": "máy lọc nước",
    "vacuum": "máy hút bụi",
    "air_purifier": "máy lọc không khí",
}


def _category_warning_lead(warnings: list[str]) -> str | None:
    for warning in warnings:
        if warning.startswith("brand_category_mismatch:"):
            parts = warning.split(":", 2)
            brand = parts[1] if len(parts) > 1 else ""
            raw_cat = parts[2] if len(parts) > 2 else ""
            cat_label = _CATEGORY_LABELS_VI.get(raw_cat, raw_cat)
            return (
                f"Hiện kho tài liệu của hãng {brand} chưa có tài liệu kỹ thuật "
                f"cho dòng {cat_label}."
            )
        if warning.startswith("no_documents_for_category:"):
            raw_cat = warning.split(":", 1)[1]
            cat_label = _CATEGORY_LABELS_VI.get(raw_cat, raw_cat)
            return (
                f"Hiện kho tài liệu chưa có tài liệu kỹ thuật cho dòng thiết bị "
                f"{cat_label}."
            )
    return None


def _fallback_response(state: QueryState) -> str:
    warning_lead = _category_warning_lead(state.source_selection_warnings)
    if warning_lead:
        return (
            f"{warning_lead} Mình không suy diễn thông số hay hướng dẫn sửa chữa "
            "khi chưa có nguồn. Bạn vui lòng kiểm tra lại hãng/mã model trên tem máy, "
            "hoặc bấm **Xác nhận tạo phiếu** hỗ trợ kỹ thuật để được kiểm tra trực tiếp."
        )

    device_parts = [*_canonical(state, "brand"), *_canonical(state, "product_model")]
    errors = _canonical(state, "error_code")
    if (
        device_parts
        and errors
        and (state.requires_retrieval or state.evidence_bundle.sub_query_results)
    ):
        device_scope = " / ".join(device_parts)
        err_list = ", ".join(errors)
        return (
            f"Trong các tài liệu hiện có của phạm vi {device_scope} không ghi nhận "
            f"mã lỗi {err_list} (chưa tìm thấy dữ liệu xác thực cho {_scope_text(state)}). "
            "Mình không suy diễn nguyên nhân hay hướng dẫn sửa chữa khi chưa có nguồn. "
            "Bạn vui lòng kiểm tra lại ký hiệu mã lỗi hiển thị trên màn hình, cung cấp "
            "mã model cụ thể trên tem máy, hoặc bấm **Xác nhận tạo phiếu** hỗ trợ "
            "kỹ thuật để kỹ thuật viên kiểm tra trực tiếp."
        )

    scope = _scope_text(state)
    if scope:
        lead = (
            f"Mình chưa tìm thấy tài liệu hoặc dữ liệu xác thực cho {scope} "
            "trong kho tài liệu hiện có."
        )
    else:
        lead = (
            "Mình chưa tìm thấy tài liệu hoặc dữ liệu xác thực cho câu hỏi này "
            "trong kho tài liệu hiện có."
        )
    return (
        f"{lead} Mình không suy diễn thông số hay hướng dẫn sửa chữa khi chưa có nguồn. "
        "Bạn vui lòng kiểm tra lại mã model, hoặc tạo phiếu hỗ trợ kỹ thuật để được "
        "kiểm tra trực tiếp."
    )


def _retrieval_error_response() -> str:
    return (
        "Hiện mình chưa truy xuất được tài liệu do kết nối tạm thời gián đoạn. "
        "Mình không khẳng định là không có tài liệu và không suy diễn khi chưa có nguồn. "
        "Bạn vui lòng thử lại sau một lát; nếu vẫn lỗi, tạo phiếu hỗ trợ kỹ thuật "
        "để được kiểm tra trực tiếp."
    )


def render_template_response(state: QueryState) -> str:
    """Render a deterministic answer for every non-retrieval strategy."""
    strategy = state.strategy
    if strategy == QueryStrategy.REJECT_INVALID_INPUT:
        return _invalid_response(state)
    if strategy == QueryStrategy.SAFE_RESPONSE:
        return _safe_response()
    if strategy == QueryStrategy.DIRECT_RESPONSE:
        return _direct_response(state)
    if strategy == QueryStrategy.OUT_OF_DOMAIN_RESPONSE:
        return _ood_response()
    if strategy == QueryStrategy.CLARIFICATION:
        return _clarification_response(state)
    if strategy == QueryStrategy.ACTION_WORKFLOW:
        return _action_response(state)
    if state.retrieval_errors:
        return _retrieval_error_response()
    return _fallback_response(state)
