"""
Process Workflow Graph — Separate graph for message processing.

This graph handles the processing logic that was previously in _process_node.
You can design complex processing workflows here with multiple nodes.
"""

import logging
from typing import Any

from langgraph.graph import END, START, StateGraph
from typing_extensions import TypedDict

from app.config import Settings
from app.services.agents.llm_factory import _create_llm

logger = logging.getLogger(__name__)


class ProcessState(TypedDict):
    """State for the process workflow graph."""
    message: str
    processed_message: str
    metadata: dict[str, Any]


async def _process_input_node(state: ProcessState) -> dict:
    """
    Process input node — handle input preprocessing.
    
    Extend here for:
        - RAG context retrieval
        - Intent classification
        - Prompt augmentation
        - Input sanitization
    """

    logger.info(
        "Processing input",
        extra={"message_length": len(state["message"])},
    )

    # Demo: Add system context to user message
    original_message = state["message"]
    
    # Example preprocessing: add instruction context
    system_instruction = (
        "You are a helpful AI assistant. "
        "Provide clear, concise, and accurate answers.\n\n"
    )
    
    processed = system_instruction + f"User: {original_message}\n\nAssistant:"
    
    logger.info(
        "Input processed with system instruction",
        extra={"original_length": len(original_message), "processed_length": len(processed)},
    )

    return {
        "processed_message": processed,
        "metadata": {
            "processing_steps": ["system_instruction_added"],
            "original_message": original_message,
        },
    }


async def _llm_invoke_node(state: ProcessState, settings: Settings) -> dict:
    """
    LLM invocation node — call the LLM with processed message.
    
    This node handles the actual LLM call and returns the response.
    """
    llm = _create_llm(settings)
    
    logger.info("Invoking LLM", extra={"provider": settings.llm_provider})
    
    response = await llm.ainvoke(state["processed_message"])
    
    usage = {}
    if hasattr(response, "usage_metadata") and response.usage_metadata:
        usage = dict(response.usage_metadata)
    
    # Get model name safely across providers
    model_name = getattr(llm, "model_name", None) or getattr(
        llm, "model", "unknown"
    )
    
    metadata = state.get("metadata", {})
    metadata["usage"] = usage
    metadata["model"] = model_name
    metadata["response_content"] = response.content
    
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