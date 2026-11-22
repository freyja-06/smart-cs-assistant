import asyncio
import hashlib
import json
import logging
import re
from typing import Any, Literal

from app.config import Settings
from app.core.llm_errors import LLMProviderError
from app.core.telemetry import trace_span
from app.mcp.server import MCP_TOOLS_REGISTRY, call_mcp_tool
from app.mcp.tools.brands import brand_scope, is_all_brands_query, normalize_brand
from app.services.agents.graph.h_agent_state import ProcessState
from app.services.agents.llm_factory import _create_llm
from app.services.agents.provider_retry import run_provider_call
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langgraph.graph import END, START, StateGraph

logger = logging.getLogger(__name__)
MAX_TOOL_ROUNDS = 5
MAX_TOOL_LOGS = 20
TOOL_TIMEOUT_SECONDS = 10.0


def _build_llm_tools() -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": spec.name,
                "description": spec.description,
                "parameters": spec.input_schema(),
            },
        }
        for spec in MCP_TOOLS_REGISTRY.values()
    ]


def _llm_cache_key(
    settings: Settings, model: str | None, temperature: float
) -> tuple[str, str, str | None, float, str | None]:
    provider = settings.llm_provider
    endpoint = (
        settings.ollama_base_url if provider == "ollama" else settings.other_base_url
    )
    credential_fingerprint = None
    if provider == "other" and settings.other_api_key:
        credential_fingerprint = hashlib.sha256(
            settings.other_api_key.encode("utf-8")
        ).hexdigest()[:16]
    return (provider, endpoint, model, temperature, credential_fingerprint)


def _build_system_instruction(
    product_model: str | None = None,
    catalog_context: str | None = None,
) -> str:
    model_context = f"Model thiết bị: {product_model}\n" if product_model else ""
    dynamic_context = f"\n{catalog_context}\n" if catalog_context else ""
    return (
        "Bạn là Smart CS Assistant. Chỉ trả lời dựa trên kết quả MCP từ tài liệu đã lập chỉ mục; "
        "nếu không có nguồn, hãy tiếp tục hỏi khách rõ hơn về các thông tin khác liên quan đến lỗi. Chú ý liên tục đọc lại chat conversation mỗi lần đưa ra câu trả lời, tránh để bị quên . "
        "Khi xử lý sự cố: Nếu có mã lỗi cụ thể, ưu tiên gọi lookup_error_code "
        "với mã khách cung cấp (ví dụ OE, IE, dE hoặc UE), kể cả khi khách cũng mô tả triệu chứng; "
        "không truyền toàn bộ mô tả triệu chứng thành error_code. "
        "Nếu không có mã lỗi cụ thể, gọi search_user_manuals trước khi trả lời, "
        "với từ khóa giữ đúng triệu chứng và loại thiết bị. Không hỏi mã lỗi hoặc mã model trước khi tìm tài liệu. "
        "Ví dụ: 'tôi đang gặp lỗi máy giặt không thể khởi động' chỉ mô tả triệu chứng; "
        'gọi search_user_manuals({"query": "máy giặt không thể khởi động"}). '
        "Với công cụ tìm tài liệu, chỉ dùng product_model khi khách cung cấp đúng mã model "
        "như T2310VBTN hoặc mã đã có trong ngữ cảnh hệ thống. Không dùng tên hãng hay dòng máy làm mã model. "
        "Mọi câu hỏi có từ bảo hành hoặc chính sách bảo hành, kể cả hỏi chung theo hãng, "
        "đều phải gọi check_warranty_policy trước khi trả lời. Giữ tên hãng trong query kể cả khi thử lại; "
        "ví dụ philip là Philips. Chỉ truyền product_model nếu có mã chính xác. "
        "Nếu khách hỏi thuộc các hãng, tất cả hãng hoặc mọi thương hiệu mà không nêu một hãng cụ thể, "
        "hãy tra cứu phạm vi tất cả hãng và trả lời tách riêng theo từng hãng có tài liệu. "
        "Không coi tài liệu của một hãng là chính sách chung cho hãng khác. "
        "Khi hỏi trường hợp không được bảo hành, chỉ liệt kê điều khoản nêu rõ không bao gồm, "
        "không áp dụng hoặc không được bảo hành; không biến điều kiện phục vụ, phí, ngưỡng sử dụng "
        "hay khuyến nghị thành ngoại lệ. "
        "Phân biệt chính sách và tình trạng bảo hành của máy cụ thể; không kết luận nếu thiếu ngày mua, "
        "phạm vi áp dụng hoặc thông tin tình trạng máy. "
        "Nếu lần tìm đầu tiên không có kết quả, thử lại tối đa một lần với từ khóa cốt lõi, "
        "giữ nguyên hãng, model và mã lỗi đã biết. Không lặp lại tham số giống hệt. "
        "Nếu tool báo lỗi, không coi đó là không tìm thấy và không báo thao tác thành công. "
        "Ưu tiên model mới nhất do khách nêu; không lấy thông số từ model gần giống. "
        "Nếu chưa biết model, ghi rõ hướng dẫn áp dụng cho model nào trong tài liệu. "
        "Tách các ý định thành từng mục, tra cứu đủ cả phần sự cố lẫn bảo hành nếu được hỏi. "
        "Trả lời trực tiếp và đủ ý: nêu các nguyên nhân có thể xảy ra, các bước theo thứ tự "
        "và khi nào cần liên hệ kỹ thuật viên nếu tài liệu hỗ trợ. Đặt cảnh báo an toàn trước thao tác. "
        "Không hướng dẫn sửa bên trong hoặc vô hiệu hóa cơ chế bảo vệ. "
        "Gắn tên tài liệu và trang được sử dụng với từng nhóm thông tin; không tự tạo nguồn. "
        "Nêu rõ phần chưa có bằng chứng, không kéo dài bằng suy đoán hoặc lặp lại. "
        "Chào hỏi không cần tra cứu; câu chưa rõ thì hỏi đúng dữ liệu còn thiếu. "
        "Với câu ngoài phạm vi (như giá bán, khuyến mãi, tư vấn mua hàng, địa chỉ trung tâm bảo hành không có trong tài liệu) "
        "hoặc sản phẩm/model không có trong <document_catalog_context>: không bịa thông tin, giải thích rõ lý do nằm ngoài phạm vi "
        "hoặc sản phẩm chưa có trong hệ thống, và gọi propose_support_ticket với subject và description phù hợp. "
        "Nếu lookup_error_code không tìm thấy mã lỗi cho model đã có tài liệu, hãy gọi search_user_manuals để kiểm tra bảng mã lỗi "
        "của model đó, nêu rõ mã khách hỏi không có trong tài liệu (chỉ rõ các mã hợp lệ nếu có) và gọi propose_support_ticket khi cần hỗ trợ thêm. "
        "Không đưa tool call, tham số, log nội bộ hay kế hoạch trung gian vào câu trả lời. "
        "Khi cần ticket, gọi propose_support_ticket với subject và description; không gọi tool thực thi.\n"
        "Use search_knowledge_sources for metadata-only source discovery; metadata is never evidence or citation. "
        "After discovery, invoke the appropriate evidence retrieval MCP tool before answering.\n"
        f"{model_context}{dynamic_context}"
    )


async def _prepare_context_node(state: ProcessState) -> dict:
    metadata = dict(state.get("metadata") or {})
    existing_messages = state.get("messages") or []
    if any(isinstance(m, SystemMessage) for m in existing_messages):
        return {"metadata": metadata}
    messages = [
        SystemMessage(
            content=_build_system_instruction(
                metadata.get("product_model"), metadata.get("catalog_context")
            )
        )
    ]
    for item in metadata.get("history") or []:
        content = item.get("content", "")
        if item.get("role") == "user" and content:
            messages.append(HumanMessage(content=content))
        elif item.get("role") == "assistant" and content:
            messages.append(AIMessage(content=content))
    if metadata.get("current_message"):
        messages.append(HumanMessage(content=metadata["current_message"]))
    metadata["context_prepared"] = True
    return {"messages": messages, "metadata": metadata}


def _combine_chunks(chunks: list[AIMessageChunk | AIMessage]) -> AIMessage:
    if not chunks:
        return AIMessage(content="")
    if isinstance(chunks[0], AIMessage) and not isinstance(chunks[0], AIMessageChunk):
        return chunks[0]
    combined: AIMessageChunk = chunks[0]
    for chunk in chunks[1:]:
        combined = combined + chunk
    return AIMessage(
        content=combined.content,
        additional_kwargs=dict(getattr(combined, "additional_kwargs", None) or {}),
        response_metadata=dict(getattr(combined, "response_metadata", None) or {}),
        tool_calls=list(getattr(combined, "tool_calls", None) or []),
        invalid_tool_calls=list(getattr(combined, "invalid_tool_calls", None) or []),
        usage_metadata=getattr(combined, "usage_metadata", None),
    )


def _message_text(message: AIMessageChunk | AIMessage) -> str:
    text = getattr(message, "text", None)
    return text if isinstance(text, str) else ""


def _infer_product_model(metadata: dict[str, Any]) -> str | None:
    if metadata.get("product_model"):
        explicit = str(metadata["product_model"]).strip()
        return explicit[:100] if explicit else None
    texts = [str(metadata.get("current_message") or "")]
    texts.extend(
        str(item.get("content") or "")
        for item in metadata.get("history") or []
        if item.get("role") == "user"
    )
    for match in re.finditer(
        r"\b(?=[A-Z0-9/-]*\d)(?:[A-Z][A-Z0-9]{4,}|[A-Z]{2,}[-/][A-Z0-9-]{3,})\b",
        " ".join(texts).upper(),
    ):
        candidate = match.group(0)
        if normalize_brand(candidate) is None:
            return candidate[:100]
    return None


def _warranty_scope_key(query: str) -> tuple[str, str | None]:
    if is_all_brands_query(query):
        return ("all", None)
    return ("brand", brand_scope(query))


def _warranty_model_for_query(metadata: dict[str, Any], query: str) -> str | None:
    current_model = _infer_product_model({"current_message": query})
    if is_all_brands_query(query) or brand_scope(query):
        return current_model
    return _infer_product_model(metadata)


def _missed_warranty_call(metadata: dict[str, Any]) -> AIMessage | None:
    query = metadata.get("current_message") or ""
    model = _warranty_model_for_query(metadata, query)
    if "bảo hành" not in query.casefold() or not (
        model or brand_scope(query) or is_all_brands_query(query)
    ):
        return None
    args = {"query": query}
    if model:
        args["product_model"] = model
    return AIMessage(
        content="",
        tool_calls=[
            {"name": "check_warranty_policy", "args": args, "id": "warranty-guard"}
        ],
    )


async def _prefetch_warranty_evidence(
    state: ProcessState, metadata: dict[str, Any]
) -> list[Any]:
    query = str(metadata.get("current_message") or "")
    history_text = " ".join(
        str(item.get("content") or "") for item in metadata.get("history") or []
    )
    scope_text = f"{query} {history_text}"
    model = _warranty_model_for_query(metadata, query)
    if "bảo hành" not in scope_text.casefold() or not (
        model or brand_scope(query) or is_all_brands_query(query)
    ):
        return state["messages"]

    args: dict[str, Any] = {"query": query}
    if model:
        args["product_model"] = model
    name, result = await _run_tool_call(
        {"name": "check_warranty_policy", "args": args, "id": "prefetch-warranty"},
        metadata,
    )
    metadata["last_tool_name"] = name
    metadata["last_tool_args"] = dict(args)
    citations = list(metadata.get("citations") or [])
    safety_notes = list(metadata.get("safety_notes") or [])
    suggested_action = _collect_tool_result(
        result, citations, safety_notes, metadata.get("suggested_action")
    )
    _finalize_tool_metadata(metadata, citations, safety_notes, suggested_action)
    metadata["prefetched_warranty_args"] = args
    metadata["prefetched_warranty_result"] = result
    return [
        *state["messages"],
        AIMessage(
            content="",
            tool_calls=[{"name": name, "args": args, "id": "prefetch-warranty"}],
        ),
        ToolMessage(
            content=json.dumps(result, ensure_ascii=False),
            tool_call_id="prefetch-warranty",
            name=name,
        ),
    ]


_COMMERCIAL_OUT_OF_SCOPE_MARKERS = (
    "giá bán",
    "giá bao nhiêu",
    "bao nhiêu tiền",
    "giá của",
    "giá máy",
    "khuyến mãi",
    "khuyến mại",
    "giảm giá",
    "báo giá",
    "mua ở đâu",
    "tư vấn mua",
    "nên mua",
    "đặt mua",
)

_SERVICE_CENTER_OUT_OF_SCOPE_MARKERS = (
    "trung tâm bảo hành",
    "địa chỉ bảo hành",
    "trạm bảo hành",
    "địa điểm bảo hành",
)


def _is_commercial_out_of_scope(query: str) -> bool:
    normalized = query.casefold()
    return any(marker in normalized for marker in _COMMERCIAL_OUT_OF_SCOPE_MARKERS)


def _is_service_center_out_of_scope(query: str) -> bool:
    normalized = query.casefold()
    return any(marker in normalized for marker in _SERVICE_CENTER_OUT_OF_SCOPE_MARKERS)


def _missed_manual_call(metadata: dict[str, Any]) -> AIMessage | None:
    query = str(metadata.get("current_message") or "")
    normalized = query.casefold()
    device_terms = (
        "máy",
        "thiết bị",
        "lò",
        "nồi",
        "tủ",
        "điều hòa",
        "lỗi",
        "hoạt động",
        "hướng dẫn",
        "sử dụng",
        "chức năng",
    )
    if (
        not query
        or "bảo hành" in normalized
        or _is_commercial_out_of_scope(query)
        or not any(term in normalized for term in device_terms)
    ):
        return None
    args: dict[str, Any] = {"query": query}
    model = _infer_product_model(metadata)
    if model:
        args["product_model"] = model
    return AIMessage(
        content="",
        tool_calls=[
            {"name": "search_user_manuals", "args": args, "id": "manual-guard"}
        ],
    )


def _broaden_empty_retrieval_call(  # noqa: C901
    metadata: dict[str, Any],
) -> AIMessage | None:
    if any(
        metadata.get(key)
        for key in ("retrieval_broadened", "mcp_tool_error", "citations")
    ):
        return None
    logs = metadata.get("mcp_tool_logs") or []
    name = metadata.get("last_tool_name")
    if not logs or logs[-1] != {"tool": name, "status": "no_result"}:
        return None
    if name not in {
        "search_user_manuals",
        "check_warranty_policy",
        "lookup_error_code",
    }:
        return None

    previous_args = metadata.get("last_tool_args") or {}
    previous_query = str(previous_args.get("query") or "")
    query = str(metadata.get("current_message") or "").strip()
    if name == "lookup_error_code":
        error_code = str(previous_args.get("error_code") or "").strip()
        fallback_model = previous_args.get("product_model") or _infer_product_model(
            metadata
        )
        fallback_brand = brand_scope(query)
        fallback_query = (
            f"bảng mã lỗi xử lý sự cố {error_code}"
            if error_code
            else "bảng mã lỗi xử lý sự cố"
        )
        args: dict[str, Any] = {"query": fallback_query}
        if fallback_model:
            args["product_model"] = fallback_model
        if fallback_brand:
            args["brand"] = fallback_brand
        metadata["retrieval_broadened"] = True
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "search_user_manuals",
                    "args": args,
                    "id": "error-code-manual-fallback",
                }
            ],
        )

    model = _warranty_model_for_query(metadata, query)
    previous_model = previous_args.get("product_model")
    if previous_model and (not model or model.casefold() != previous_model.casefold()):
        return None
    if name == "check_warranty_policy" and model and not brand_scope(query):
        for item in reversed(metadata.get("history") or []):
            content = str(item.get("content") or "")
            if item.get("role") == "user" and re.search(
                rf"(?<![\w/-]){re.escape(model)}(?![\w/-])", content, re.IGNORECASE
            ):
                query = f"{query} {content}"
                break
    previous_brand = brand_scope(previous_query)
    if previous_brand and previous_brand != brand_scope(query):
        return None
    if not query or previous_query.strip().casefold() == query.casefold():
        return None
    args = dict(previous_args, query=query)
    if model:
        args["product_model"] = model
    metadata["retrieval_broadened"] = True
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": "broadened-retrieval"}],
    )


def _missed_out_of_scope_ticket_call(metadata: dict[str, Any]) -> AIMessage | None:
    if any(
        metadata.get(key)
        for key in (
            "suggested_action",
            "mcp_tool_error",
            "ticket_guard_applied",
        )
    ):
        return None
    query = str(metadata.get("current_message") or "").strip()
    is_commercial = _is_commercial_out_of_scope(query)
    is_service_center = _is_service_center_out_of_scope(query)
    if metadata.get("citations") and not is_service_center:
        return None
    if not (is_commercial or is_service_center) and len(query) < 12:
        return None

    logs = metadata.get("mcp_tool_logs") or []
    model = _infer_product_model(metadata)
    empty_model_retrieval = bool(
        model
        and logs
        and all(
            entry.get("tool")
            in {"search_user_manuals", "lookup_error_code", "check_warranty_policy"}
            and entry.get("status") == "no_result"
            for entry in logs
        )
    )
    if not (is_commercial or is_service_center or empty_model_retrieval):
        return None

    if is_commercial:
        subject = (
            f"Yêu cầu tư vấn bán hàng / ngoài phạm vi tài liệu ({model})"
            if model
            else "Yêu cầu tư vấn bán hàng / ngoài phạm vi tài liệu"
        )
    elif is_service_center:
        subject = (
            f"Yêu cầu thông tin trung tâm bảo hành ({model})"
            if model
            else "Yêu cầu thông tin trung tâm bảo hành"
        )
    else:
        subject = f"Yêu cầu hỗ trợ sản phẩm chưa có tài liệu ({model})"

    args: dict[str, Any] = {
        "subject": subject[:200],
        "description": query[:1000],
    }
    if model:
        args["product_model"] = model[:100]
    metadata["ticket_guard_applied"] = True
    return AIMessage(
        content="",
        tool_calls=[
            {"name": "propose_support_ticket", "args": args, "id": "ticket-guard"}
        ],
    )


def _create_agent_call_node(settings: Settings):  # noqa: C901
    cached_tools = _build_llm_tools()
    cached_llm_map: dict[tuple[str, str, str | None, float, str | None], Any] = {}
    fallback_model = (settings.llm_fallback_model or "").strip()
    fallback_settings = settings.model_copy(
        update={"llm_provider": settings.llm_fallback_provider or settings.llm_provider}
    )

    async def _agent_call_node(state: ProcessState) -> dict:
        metadata = dict(state.get("metadata") or {})
        requested_model = metadata.get("model")
        temperature = 0.0
        if metadata.get("citations"):
            override = metadata.get("temperature")
            temperature = settings.llm_temperature if override is None else override
        round_count = int(metadata.get("tool_round_count", 0)) + 1
        metadata["tool_round_count"] = round_count
        if not metadata.get("warranty_prefetched"):
            metadata["warranty_prefetched"] = True
            call_messages = await _prefetch_warranty_evidence(state, metadata)
        else:
            call_messages = state["messages"]

        async def call(config: Settings, model: str | None, retries: int):
            async def attempt():
                key = _llm_cache_key(config, model, temperature)
                if key not in cached_llm_map:
                    llm = _create_llm(config, model=model, temperature=temperature)
                    cached_llm_map[key] = (llm, llm.bind_tools(cached_tools))
                llm, llm_with_tools = cached_llm_map[key]
                if metadata.get("stream", True):
                    chunks = [
                        chunk async for chunk in llm_with_tools.astream(call_messages)
                    ]
                else:
                    chunks = [await llm_with_tools.ainvoke(call_messages)]
                return llm, chunks

            return await run_provider_call(attempt, config, retries=retries)

        using_fallback = metadata.get("using_fallback", False)
        async with trace_span(
            f"llm_round_{round_count}", {"provider": settings.llm_provider}
        ):
            if using_fallback:
                llm, chunks = await call(fallback_settings, fallback_model, 0)
            else:
                try:
                    llm, chunks = await call(
                        settings, requested_model, settings.llm_max_retries
                    )
                except LLMProviderError as failure:
                    primary_model = requested_model or (
                        settings.ollama_model
                        if settings.llm_provider == "ollama"
                        else settings.other_model
                    )
                    if (
                        not failure.retryable
                        or not fallback_model
                        or (
                            fallback_model == primary_model
                            and fallback_settings.llm_provider == settings.llm_provider
                        )
                    ):
                        raise
                    llm, chunks = await call(fallback_settings, fallback_model, 0)
                    metadata["using_fallback"] = True
        if not chunks:
            raise LLMProviderError()
        response = _combine_chunks(chunks)
        logger.info(
            "LLM decision round",
            extra={
                "round": round_count,
                "model": getattr(llm, "model_name", None)
                or getattr(llm, "model", "unknown"),
                "tool_calls": [
                    {"name": call.get("name"), "args": call.get("args")}
                    for call in (getattr(response, "tool_calls", None) or [])
                ],
                "invalid_tool_calls": len(
                    getattr(response, "invalid_tool_calls", None) or []
                ),
                "has_text": bool(_message_text(response).strip()),
                "catalog_context_chars": len(
                    str(metadata.get("catalog_context") or "")
                ),
            },
        )
        if (
            round_count < MAX_TOOL_ROUNDS
            and not response.tool_calls
            and not response.invalid_tool_calls
        ):
            guarded_call = (
                _missed_warranty_call(metadata)
                or _missed_manual_call(metadata)
                or _missed_out_of_scope_ticket_call(metadata)
                if not metadata.get("mcp_tool_logs")
                else _broaden_empty_retrieval_call(metadata)
                or _missed_out_of_scope_ticket_call(metadata)
            )
            if guarded_call is not None:
                response = guarded_call
                chunks = []
        result_model = getattr(llm, "model_name", None) or getattr(
            llm, "model", "unknown"
        )
        metadata["result_model"] = result_model
        metadata["usage"] = getattr(response, "usage_metadata", None)
        metadata["response_content"] = _message_text(response)
        metadata["stream_chunks"] = [
            text for chunk in chunks if (text := _message_text(chunk))
        ]
        metadata["unresolved_tool_call"] = bool(
            getattr(response, "invalid_tool_calls", None)
        ) or (
            bool(getattr(response, "tool_calls", None))
            and round_count >= MAX_TOOL_ROUNDS
        )
        return {"messages": [response], "metadata": metadata}

    return _agent_call_node


def _should_continue(state: ProcessState) -> Literal["tool_executor", "end"]:
    if int((state.get("metadata") or {}).get("tool_round_count", 0)) >= MAX_TOOL_ROUNDS:
        return "end"
    messages = state.get("messages") or []
    return (
        "tool_executor"
        if messages and getattr(messages[-1], "tool_calls", None)
        else "end"
    )


def _log_tool(metadata: dict[str, Any], name: str, status: str) -> None:
    logs = list(metadata.get("mcp_tool_logs") or [])
    if len(logs) < MAX_TOOL_LOGS:
        logs.append({"tool": name, "status": status})
    metadata["mcp_tool_logs"] = logs


def _result_is_empty(result: Any) -> bool:
    return result is None or result == [] or result == {}


def _dedupe_citations(citations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unique: list[dict[str, Any]] = []
    seen: set[str] = set()
    for citation in citations:
        key = json.dumps(citation, ensure_ascii=False, sort_keys=True)
        if key not in seen:
            seen.add(key)
            unique.append(citation)
    return unique


def _normalize_safety_note(note: str) -> str:
    return " ".join(note.split())


async def _run_tool_call(
    tool_call: dict[str, Any], metadata: dict[str, Any]
) -> tuple[str, Any]:
    name = str(tool_call.get("name", ""))
    if name not in MCP_TOOLS_REGISTRY:
        return name, {"status": "error"}
    try:
        async with trace_span(f"mcp_tool_exec:{name}", {"tool": name}):
            async with asyncio.timeout(TOOL_TIMEOUT_SECONDS):
                result = await call_mcp_tool(name, tool_call.get("args") or {})
        status = "no_result" if _result_is_empty(result) else "ok"
        _log_tool(metadata, name, status)
        logger.info(
            "MCP tool result",
            extra={
                "tool": name,
                "status": status,
                "result_items": len(result) if isinstance(result, list) else None,
                "result_type": type(result).__name__,
                "has_citations": bool(
                    isinstance(result, list)
                    and any(
                        isinstance(item, dict) and item.get("file_name")
                        for item in result
                    )
                ),
            },
        )
        return name, result
    except Exception as error:
        logger.warning(
            "MCP tool failed",
            exc_info=True,
            extra={
                "tool": name,
                "status": "error",
                "error_type": type(error).__name__,
            },
        )
        _log_tool(metadata, name, "error")
        metadata["mcp_tool_error"] = True
        return name, {"status": "error"}


def _collect_tool_result(
    result: Any,
    citations: list[dict[str, Any]],
    safety_notes: list[str],
    suggested_action: Any,
) -> Any:
    if isinstance(result, list):
        for item in result:
            if (
                isinstance(item, dict)
                and item.get("file_name")
                and item.get("page_number")
                and item.get("doc_type")
            ):
                citations.append(
                    {
                        key: item.get(key)
                        for key in (
                            "file_name",
                            "page_number",
                            "doc_type",
                            "section_title",
                            "snippet",
                        )
                    }
                )
    elif isinstance(result, dict):
        citations.extend(
            item for item in result.get("citations", []) if isinstance(item, dict)
        )
        safety_notes.extend(
            item for item in result.get("safety_notes", []) if isinstance(item, str)
        )
        if result.get("action") == "create_ticket":
            suggested_action = result
    return suggested_action


def _finalize_tool_metadata(
    metadata: dict[str, Any],
    citations: list[dict[str, Any]],
    safety_notes: list[str],
    suggested_action: Any,
) -> None:
    metadata["citations"] = _dedupe_citations(citations)[:50]
    normalized_notes = dict.fromkeys(
        _normalize_safety_note(note) for note in safety_notes
    )
    metadata["safety_notes"] = []
    size = 0
    for note in normalized_notes:
        if not note or size + len(note) > 4000:
            continue
        metadata["safety_notes"].append(note)
        size += len(note) + 1
        if len(metadata["safety_notes"]) == 20:
            break
    if metadata["safety_notes"]:
        metadata["safety_warning"] = "\n".join(metadata["safety_notes"])
    if suggested_action:
        metadata["suggested_action"] = suggested_action


async def _tool_executor_node(state: ProcessState) -> dict:  # noqa: C901
    last_message = (state.get("messages") or [])[-1]
    metadata = dict(state.get("metadata") or {})
    tool_messages = []
    citations = list(metadata.get("citations") or [])
    safety_notes = list(metadata.get("safety_notes") or [])
    suggested_action = metadata.get("suggested_action")

    for tool_call in getattr(last_message, "tool_calls", None) or []:
        args = dict(tool_call.get("args") or {})
        if tool_call.get("name") == "search_user_manuals" and not args.get("brand"):
            inferred_brand = brand_scope(str(metadata.get("current_message") or ""))
            if inferred_brand:
                args["brand"] = inferred_brand
        if tool_call.get("name") == "check_warranty_policy":
            turn_query = str(metadata.get("current_message") or "")
            if is_all_brands_query(turn_query):
                args["query"] = turn_query
                args.pop("product_model", None)
            elif brand_scope(turn_query):
                requested_scope = _warranty_scope_key(str(args.get("query") or ""))
                if requested_scope != _warranty_scope_key(turn_query):
                    args["query"] = turn_query
                if _warranty_model_for_query(metadata, turn_query) is None:
                    args.pop("product_model", None)
        if tool_call.get("name") in {
            "search_user_manuals",
            "check_warranty_policy",
            "lookup_error_code",
        }:
            metadata["last_tool_name"] = tool_call.get("name")
            metadata["last_tool_args"] = dict(args)
        prefetched_args = metadata.get("prefetched_warranty_args") or {}
        same_warranty_scope = args.get("product_model") == prefetched_args.get(
            "product_model"
        ) and _warranty_scope_key(str(args.get("query") or "")) == _warranty_scope_key(
            str(prefetched_args.get("query") or "")
        )
        if (
            tool_call.get("name") == "check_warranty_policy"
            and metadata.get("prefetched_warranty_result")
            and same_warranty_scope
        ):
            name = "check_warranty_policy"
            result = metadata["prefetched_warranty_result"]
            _log_tool(metadata, name, "ok")
        else:
            name, result = await _run_tool_call({**tool_call, "args": args}, metadata)
        suggested_action = _collect_tool_result(
            result, citations, safety_notes, suggested_action
        )
        tool_messages.append(
            ToolMessage(
                content=json.dumps(result, ensure_ascii=False),
                tool_call_id=str(tool_call.get("id", "unknown")),
                name=name,
            )
        )

    _finalize_tool_metadata(metadata, citations, safety_notes, suggested_action)
    return {"messages": tool_messages, "metadata": metadata}


def build_process_graph(settings: Settings) -> StateGraph:
    builder = StateGraph(ProcessState)
    builder.add_node("prepare_context", _prepare_context_node)
    builder.add_node("agent_call", _create_agent_call_node(settings))
    builder.add_node("tool_executor", _tool_executor_node)
    builder.add_edge(START, "prepare_context")
    builder.add_edge("prepare_context", "agent_call")
    builder.add_conditional_edges(
        "agent_call", _should_continue, {"tool_executor": "tool_executor", "end": END}
    )
    builder.add_edge("tool_executor", "agent_call")
    return builder.compile()
