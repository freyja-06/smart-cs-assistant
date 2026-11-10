"""
Process Workflow Graph — Separate graph for message processing.

This graph handles the processing logic that was previously in _process_node.
You can design complex processing workflows here with multiple nodes.
"""

import json
import logging
from typing import Any

from app.config import Settings
from app.core.telemetry import trace_span
from app.mcp.server import MCP_TOOLS_REGISTRY, call_mcp_tool
from app.services.agents.llm_factory import _create_llm
from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from typing_extensions import TypedDict

logger = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 5


class ProcessState(TypedDict):
    """State for the process workflow graph."""

    message: str
    processed_message: str
    metadata: dict[str, Any]


async def _process_input_node(state: ProcessState) -> dict:
    """
    Process input node — handle input preprocessing.
    """
    original_message = state["message"]
    metadata = dict(state.get("metadata") or {})
    product_model = metadata.get("product_model")

    logger.info(
        "Processing input",
        extra={
            "message_length": len(original_message),
            "product_model": product_model,
        },
    )

    model_context = (
        f"Model thiết bị của khách hàng: {product_model}\n" if product_model else ""
    )

    system_instruction = (
        "Bạn là Trợ lý Chăm sóc Khách hàng thông minh (Smart CS Assistant) chuyên hỗ trợ "
        "kỹ thuật, hướng dẫn sử dụng, giải đáp mã lỗi và chính sách bảo hành thiết bị.\n\n"
        "QUY TẮC BẮT BUỘC:\n"
        "1. KHI NGƯỜI DÙNG HỎI VỀ MÃ LỖI, VẬN HÀNH, HƯỚNG DẪN HOẶC BẢO HÀNH:\n"
        "   - Bắt buộc phải kích hoạt MCP tool phù hợp (`lookup_error_code`, `search_user_manuals`, `check_warranty_policy`).\n"
        "   - Nếu người dùng hỏi mã lỗi (ví dụ: LE, OE, IE, UE, dE...), kích hoạt ngay tool `lookup_error_code` "
        "với `error_code` tương ứng và `product_model` (nếu có).\n"
        "2. CẤU TRÚC PHẢN HỒI CHO MÃ LỖI:\n"
        "   - Nguyên nhân (cause): Giải thích rõ ràng nguyên nhân phát sinh lỗi.\n"
        "   - Từng bước xử lý (steps): Đưa ra các bước tự kiểm tra và khắc phục cụ thể tại nhà kèm trích dẫn số trang tài liệu (source: file_name, page_number).\n"
        "   - Lưu ý an toàn (safety_notes): Cảnh báo an toàn bắt buộc (như ngắt nguồn điện, khóa van nước trước khi kiểm tra).\n"
        "3. NGUYÊN TẮC CHỐNG HALLUCINATION:\n"
        "   - Không tự bịa đặt thông tin kỹ thuật không có trong tài liệu.\n"
        "   - Nếu sau khi tra cứu không có thông tin hoặc câu hỏi ngoài phạm vi tài liệu: Lịch sự từ chối và "
        "gợi ý tạo Support Ticket (sử dụng cụm từ hoặc cấu trúc gợi ý `suggested_action: create_ticket` để người dùng xác nhận trên giao diện).\n\n"
        f"{model_context}"
    )

    processed = f"{system_instruction}\nUser: {original_message}\n\nAssistant:"

    logger.info(
        "Input processed with system instruction",
        extra={
            "original_length": len(original_message),
            "processed_length": len(processed),
        },
    )

    metadata["processing_steps"] = ["system_instruction_added"]
    metadata["original_message"] = original_message

    return {
        "processed_message": processed,
        "metadata": metadata,
    }


def _build_llm_tools() -> list[dict[str, Any]]:
    """Chuyển MCP tool specs (Pydantic handler + schema) sang định dạng OpenAI tool calling."""
    tools: list[dict[str, Any]] = []
    for spec in MCP_TOOLS_REGISTRY.values():
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": spec.input_model.model_json_schema(),
                },
            }
        )
    return tools


async def _llm_invoke_node(state: ProcessState, settings: Settings) -> dict:
    """
    LLM invocation node — call the LLM with processed message.

    Binds all registered MCP tools (search_user_manuals / lookup_error_code /
    check_warranty_policy / create_support_ticket) via `bind_tools` and runs a
    ReAct-style tool loop: while the LLM emits tool_calls, execute the MCP tool
    (Hybrid Search RRF cho lookup) và đưa kết quả ngược vào conversation.
    Kết thúc khi LLM trả lời cuối cùng (không tool_calls).
    """
    llm = _create_llm(settings)
    llm_with_tools = llm.bind_tools(_build_llm_tools())

    logger.info(
        "Invoking LLM",
        extra={
            "provider": settings.llm_provider,
            "tools": list(MCP_TOOLS_REGISTRY),
        },
    )

    messages = [HumanMessage(content=str(state.get("processed_message") or ""))]
    async with trace_span("llm_round_1", {"provider": settings.llm_provider}):
        response = await llm_with_tools.ainvoke(messages)

    usage = {}
    if hasattr(response, "usage_metadata") and response.usage_metadata:
        usage = dict(response.usage_metadata)

    # Get model name safely across providers
    model_name = getattr(llm, "model_name", None) or getattr(llm, "model", "unknown")

    metadata = dict(state.get("metadata") or {})
    metadata["usage"] = usage
    metadata["model"] = model_name

    final_content = response.content
    for _ in range(MAX_TOOL_ROUNDS):
        tool_calls = getattr(response, "tool_calls", None) or []
        if not tool_calls:
            break

        messages.append(response)
        for tool_call in tool_calls:
            name = (
                tool_call.get("name") if isinstance(tool_call, dict) else tool_call.name
            )
            args = (
                tool_call.get("args") or {}
                if isinstance(tool_call, dict)
                else (tool_call.args or {})
            )
            tool_call_id = (
                tool_call.get("id") if isinstance(tool_call, dict) else tool_call.id
            )
            spec = MCP_TOOLS_REGISTRY.get(name)
            if spec is None:
                logger.warning("Unknown MCP tool requested", extra={"tool": str(name)})
                messages.append(
                    ToolMessage(
                        content=json.dumps(
                            {"error": f"Tool '{name}' is not available."}
                        ),
                        tool_call_id=str(tool_call_id),
                        name=str(name),
                    )
                )
                continue

            if spec.requires_user_confirmation:
                # create_support_ticket yêu cầu xác nhận từ UI — trả kết quả hướng dẫn cho LLM
                logger.info(
                    "Skipping MCP tool that requires user confirmation",
                    extra={"tool": str(name)},
                )
                messages.append(
                    ToolMessage(
                        content=json.dumps(
                            {
                                "status": "requires_user_confirmation",
                                "suggested_action": "create_ticket",
                                "payload": args,
                                "message": (
                                    "Tool create_support_ticket requires customer confirmation on UI. "
                                    "Inform the customer and return suggested_action: create_ticket."
                                ),
                            },
                            ensure_ascii=False,
                        ),
                        tool_call_id=str(tool_call_id),
                        name=str(name),
                    )
                )
                continue

            logger.info(
                "Executing MCP Tool",
                extra={
                    "tool": str(name),
                    "arguments": args,
                    "tool_call_id": str(tool_call_id),
                },
            )
            async with trace_span(
                f"mcp_tool_exec:{name}",
                {"tool": str(name), "arguments": args},
            ):
                result = await call_mcp_tool(name, args, user_confirmed=True)
            logger.info(
                "MCP Tool executed successfully",
                extra={
                    "tool": str(name),
                    "result_summary": str(result)[:200],
                },
            )
            messages.append(
                ToolMessage(
                    content=json.dumps(result),
                    tool_call_id=str(tool_call_id),
                    name=str(name),
                )
            )

        round_num = _ + 2
        span_name = "llm_round_2" if round_num == 2 else f"llm_round_{round_num}"
        async with trace_span(
            span_name, {"provider": settings.llm_provider, "round": round_num}
        ):
            response = await llm_with_tools.ainvoke(messages)
        final_content = response.content

    metadata["response_content"] = final_content
    return {"metadata": metadata}


def build_process_graph(settings: Settings) -> StateGraph:
    """
    Build the process workflow graph.

    Current flow:
        START → process_input → llm_invoke → END

    You can extend this with more nodes:
        - RAG retrieval
        - Context augmentation
        - Validation
        - Tool calling
        - etc.

    Args:
        settings: Application settings

    Returns:
        Compiled StateGraph
    """

    # Create a wrapper async function that properly binds settings
    async def llm_invoke_wrapper(state: ProcessState) -> dict:
        """Wrapper to properly handle async call with settings."""
        return await _llm_invoke_node(state, settings)

    builder = StateGraph(ProcessState)

    # Add nodes
    builder.add_node("process_input", _process_input_node)
    builder.add_node("llm_invoke", llm_invoke_wrapper)  # Use wrapper instead of lambda

    # Add edges
    builder.add_edge(START, "process_input")
    builder.add_edge("process_input", "llm_invoke")
    builder.add_edge("llm_invoke", END)

    return builder.compile()
