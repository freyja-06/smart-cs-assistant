"""
State schemas for LangGraph Agent.

- HAgentState: Outer Graph State (START → process → respond → END)
- ProcessState: Inner Workflow Subgraph State with add_messages reducer
"""

from typing import Annotated, Any, Sequence, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class HAgentState(TypedDict):
    """
    State schema for HAgentService Outer LangGraph.

    Flow:
        START → process → respond → END

    Fields:
        message: User input message
        history: Previous chat messages [{role, content}]
        processed_message: Message after processing (from process graph)
        response: Final LLM response
        model: Model name used
        metadata: Additional metadata (citations, safety_warning, suggested_action, usage, etc.)
    """

    message: str
    history: list[dict[str, Any]]
    processed_message: str
    response: str
    model: str
    metadata: dict[str, Any]


class ProcessState(TypedDict):
    """
    State schema for the Process Workflow Subgraph.

    Uses LangGraph's add_messages reducer for idiomatic message state management.

    Fields:
        messages: Conversation messages, automatically appended via add_messages reducer
        metadata: Extracted metadata, tool results, citations, suggested actions
    """

    messages: Annotated[list[AnyMessage], add_messages]
    metadata: dict[str, Any]
