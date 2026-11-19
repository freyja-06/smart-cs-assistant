import json
import logging
from typing import Any, Literal

from app.config import Settings
from app.core.telemetry import trace_span
from app.mcp.server import MCP_TOOLS_REGISTRY, call_mcp_tool
from app.services.agents.graph.h_agent_state import ProcessState
from app.services.agents.llm_factory import _create_llm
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


def _build_system_instruction(product_model: str | None = None) -> str:
    model_context = f"Model thiết bị: {product_model}\n" if product_model else ""
    return (
        "Bạn là Smart CS Assistant. Chỉ trả lời dựa trên kết quả MCP từ tài liệu đã lập chỉ mục; "
        "nếu không có nguồn thì nói rõ không tìm thấy và gợi ý khách tạo ticket. "
        "Khi xử lý sự cố: Nếu có mã lỗi cụ thể, ưu tiên gọi lookup_error_code "
        "với mã khách cung cấp (ví dụ OE, IE, dE hoặc UE), kể cả khi khách cũng mô tả triệu chứng; "
        "không truyền toàn bộ mô tả triệu chứng thành error_code. "
        "Nếu không có mã lỗi cụ thể, gọi search_user_manuals trước khi trả lời, "
        "với từ khóa giữ đúng triệu chứng và loại thiết bị. Không hỏi mã lỗi hoặc mã model trước khi tìm tài liệu. "
        "Ví dụ: 'tôi đang gặp lỗi máy giặt không thể khởi động' chỉ mô tả triệu chứng; "
        'gọi search_user_manuals({"query": "máy giặt không thể khởi động"}). '
        "Với công cụ tìm tài liệu, chỉ dùng product_model khi khách cung cấp đúng mã model "
        "như T2310VBTN hoặc mã đã có trong ngữ cảnh hệ thống. Không dùng tên hãng hay dòng máy làm mã model. "
        "Nếu chưa biết mã model, bỏ trường này và ghi rõ hướng dẫn áp dụng cho model nào trong tài liệu. "
        "Không đưa tool call, tham số, log nội bộ hay kế hoạch trung gian vào câu trả lời. "
        "Khi cần ticket, gọi propose_support_ticket với subject và description; không gọi tool thực thi.\n"
        f"{model_context}"
    )


async def _prepare_context_node(state: ProcessState) -> dict:
    metadata = dict(state.get("metadata") or {})
    existing_messages = state.get("messages") or []
    if any(isinstance(m, SystemMessage) for m in existing_messages):
        return {"metadata": metadata}
    messages = [
        SystemMessage(content=_build_system_instruction(metadata.get("product_model")))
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


def _create_agent_call_node(settings: Settings):
    cached_tools = _build_llm_tools()
    cached_llm_map: dict[tuple[str | None, float | None], Any] = {}

    async def _agent_call_node(state: ProcessState) -> dict:
        metadata = dict(state.get("metadata") or {})
        requested_model = metadata.get("model")
        key = (requested_model, metadata.get("temperature"))
        if key not in cached_llm_map:
            llm = _create_llm(settings, model=requested_model, temperature=key[1])
            cached_llm_map[key] = (llm, llm.bind_tools(cached_tools))
        llm, llm_with_tools = cached_llm_map[key]
        round_count = int(metadata.get("tool_round_count", 0)) + 1
        metadata["tool_round_count"] = round_count
        chunks: list[AIMessageChunk | AIMessage] = []
        async with trace_span(
            f"llm_round_{round_count}", {"provider": settings.llm_provider}
        ):
            if metadata.get("stream", True):
                async for chunk in llm_with_tools.astream(state["messages"]):
                    chunks.append(chunk)
            else:
                chunks.append(await llm_with_tools.ainvoke(state["messages"]))
        response = _combine_chunks(chunks)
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
            result = await call_mcp_tool(name, tool_call.get("args") or {})
        _log_tool(metadata, name, "no_result" if _result_is_empty(result) else "ok")
        return name, result
    except Exception:
        logger.warning("MCP tool failed", extra={"tool": name, "status": "error"})
        _log_tool(metadata, name, "error")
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


async def _tool_executor_node(state: ProcessState) -> dict:
    last_message = (state.get("messages") or [])[-1]
    metadata = dict(state.get("metadata") or {})
    tool_messages = []
    citations = list(metadata.get("citations") or [])
    safety_notes = list(metadata.get("safety_notes") or [])
    suggested_action = metadata.get("suggested_action")

    for tool_call in getattr(last_message, "tool_calls", None) or []:
        name, result = await _run_tool_call(tool_call, metadata)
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
