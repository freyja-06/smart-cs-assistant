"""
HAgentState — State definition for the Hackathon Agent graph.
"""

from typing import TypedDict, Any


class HAgentState(TypedDict):
    """
    State schema for HAgentService LangGraph.
    
    Fields:
        message: User input message
        processed_message: Message after processing (from process graph)
        response: Final LLM response
        model: Model name used
        metadata: Additional metadata (usage, etc.)
    """
    message: str
    processed_message: str
    response: str
    model: str
    metadata: dict[str, Any]
