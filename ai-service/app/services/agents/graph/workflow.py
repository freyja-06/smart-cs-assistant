"""
Process Workflow Subgraph — LangGraph state & ReAct agent pattern.

This graph handles the processing logic that the Outer Graph delegates to
in its `process` node:
    START → prepare_context → agent_call ─► (tools_condition?) ──► tool_executor ──┐
                                   ▲                                              │
                                   └──────────────────────────────────────────────┘
                                         (no tool calls)
                                                │
                                                ▼
                                               END
"""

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
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langgraph.graph import END, START, StateGraph

logger = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 5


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


def _build_system_instruction(product_model: str | None = None) -> str:
    """Xây dựng system instruction chuẩn chống hallucination và định hướng MCP tool."""
    model_context = (
        f"Model thiết bị của khách hàng: {product_model}\n" if product_model else ""
    )
    return (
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


async def _prepare_context_node(state: ProcessState) -> dict:
    """
    Node 1: Chuẩn bị messages theo đúng thứ tự:
    [SystemMessage, history messages (Human/AI), current HumanMessage].
    Nếu messages đã được khởi tạo trước đó, giữ nguyên.
    """
    metadata = dict(state.get("metadata") or {})
    product_model = metadata.get("product_model")
    history = metadata.get("history") or []
    current_message = metadata.get("current_message") or ""

    existing_messages = state.get("messages") or []
    has_system = any(isinstance(m, SystemMessage) for m in existing_messages)

    new_messages = []
    if not has_system:
        # 1. System instruction
        system_text = _build_system_instruction(product_model)
        new_messages.append(SystemMessage(content=system_text))

        # 2. History messages
        for item in history:
            role = item.get("role")
            content = item.get("content", "")
            if not content:
                continue
            if role == "user":
                new_messages.append(HumanMessage(content=content))
            elif role == "assistant":
                new_messages.append(AIMessage(content=content))

        # 3. Current user question (HumanMessage)
        if current_message:
            new_messages.append(HumanMessage(content=current_message))

    metadata["context_prepared"] = True
    return {
        "messages": new_messages,
        "metadata": metadata,
    }


def _create_agent_call_node(settings: Settings):
    """Factory tạo node agent_call với bind tools (hỗ trợ request override model/temperature & lazy caching)."""
    cached_tools = _build_llm_tools()
    cached_llm_map: dict[tuple[str | None, float | None], Any] = {}

    async def _agent_call_node(state: ProcessState) -> dict:
        metadata = dict(state.get("metadata") or {})
        req_model = metadata.get("model")
        req_temp = metadata.get("temperature")

        cache_key = (req_model, req_temp)
        if cache_key not in cached_llm_map:
            llm = _create_llm(settings, model=req_model, temperature=req_temp)
            llm_with_tools = llm.bind_tools(cached_tools) if cached_tools else llm
            cached_llm_map[cache_key] = (llm, llm_with_tools)

        llm, llm_with_tools = cached_llm_map[cache_key]

        metadata = dict(state.get("metadata") or {})
        round_count = metadata.get("tool_round_count", 0) + 1
        metadata["tool_round_count"] = round_count

        span_name = f"llm_round_{round_count}"
        async with trace_span(span_name, {"provider": settings.llm_provider}):
            response = await llm_with_tools.ainvoke(state["messages"])

        usage = {}
        if hasattr(response, "usage_metadata") and response.usage_metadata:
            usage = dict(response.usage_metadata)

        model_name = getattr(llm, "model_name", None) or getattr(
            llm, "model", "unknown"
        )
        metadata["usage"] = usage
        metadata["model"] = model_name
        metadata["response_content"] = response.content

        return {
            "messages": [response],
            "metadata": metadata,
        }

    return _agent_call_node


def _should_continue(state: ProcessState) -> Literal["tool_executor", "end"]:
    """Conditional Edge kiểm tra xem LLM có yêu cầu gọi Tool nào không."""
    metadata = state.get("metadata") or {}
    round_count = metadata.get("tool_round_count", 0)
    if round_count >= MAX_TOOL_ROUNDS:
        return "end"

    messages = state.get("messages") or []
    if not messages:
        return "end"

    last_message = messages[-1]
    tool_calls = getattr(last_message, "tool_calls", None)
    if tool_calls and len(tool_calls) > 0:
        return "tool_executor"

    return "end"


async def _tool_executor_node(state: ProcessState) -> dict:
    """Node thực thi các MCP tools do LLM yêu cầu và tích lũy citations/suggested_action."""
    messages = state.get("messages") or []
    last_message = messages[-1]
    tool_calls = getattr(last_message, "tool_calls", None) or []
    metadata = dict(state.get("metadata") or {})

    tool_messages = []
    citations = list(metadata.get("citations") or [])
    suggested_action = metadata.get("suggested_action")
    safety_warning = metadata.get("safety_warning")

    for tool_call in tool_calls:
        name = tool_call.get("name") if isinstance(tool_call, dict) else tool_call.name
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
            tool_messages.append(
                ToolMessage(
                    content=json.dumps({"error": f"Tool '{name}' is not available."}),
                    tool_call_id=str(tool_call_id),
                    name=str(name),
                )
            )
            continue

        if spec.requires_user_confirmation:
            # create_support_ticket yêu cầu xác nhận UI
            suggested_action = {
                "action": "create_ticket",
                "payload": args,
            }
            tool_messages.append(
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

        async with trace_span(
            f"mcp_tool_exec:{name}",
            {"tool": str(name), "arguments": args},
        ):
            result = await call_mcp_tool(name, args, user_confirmed=True)

        # Trích xuất citations / safety_notes nếu có
        if isinstance(result, dict):
            if "citations" in result and isinstance(result["citations"], list):
                citations.extend(result["citations"])
            if "safety_notes" in result and result["safety_notes"]:
                safety_warning = str(result["safety_notes"])

        tool_messages.append(
            ToolMessage(
                content=json.dumps(result, ensure_ascii=False),
                tool_call_id=str(tool_call_id),
                name=str(name),
            )
        )

    metadata["citations"] = citations
    if suggested_action:
        metadata["suggested_action"] = suggested_action
    if safety_warning:
        metadata["safety_warning"] = safety_warning

    return {
        "messages": tool_messages,
        "metadata": metadata,
    }


def build_process_graph(settings: Settings) -> StateGraph:
    """
    Xây dựng Sub-graph quy trình xử lý ReAct Agent chuẩn LangGraph.

    Graph flow:
        START ─► prepare_context ─► agent_call ─► (should_continue?)
                                         ▲             │
                                         │             ├── [tool_executor] ──┐
                                         └─────────────┴─────────────────────┘
                                                       │
                                                    [end] ──► END
    """
    builder = StateGraph(ProcessState)

    agent_call_node = _create_agent_call_node(settings)

    builder.add_node("prepare_context", _prepare_context_node)
    builder.add_node("agent_call", agent_call_node)
    builder.add_node("tool_executor", _tool_executor_node)

    builder.add_edge(START, "prepare_context")
    builder.add_edge("prepare_context", "agent_call")

    builder.add_conditional_edges(
        "agent_call",
        _should_continue,
        {
            "tool_executor": "tool_executor",
            "end": END,
        },
    )

    builder.add_edge("tool_executor", "agent_call")

    return builder.compile()
