"""
HAgentService — Hackathon Agent built with LangGraph.

This is the MINIMAL template:
    - 2 nodes: process → respond
    - 1 edge:  process → respond
    - State:   HAgentState (TypedDict)

The process node delegates to a separate workflow graph (workflow.py)
where you can design complex processing logic with LLM calls.

The respond node simply reads the state and returns the final response.

To extend for hackathon:
    1. Add nodes to the process workflow graph (workflow.py)
    2. Add conditional edges for routing logic
    3. Extend HAgentState with extra fields
    4. Add custom processing logic in workflow.py

The invoke() and stream() methods satisfy the AgentService interface,
so the API layer never needs to change.
"""

import logging
import time
from typing import Any, AsyncIterator

from app.config import Settings
from app.services.agents.graph.h_agent_state import HAgentState, ProcessState
from app.services.agents.graph.workflow import build_process_graph
from app.services.agents.llm_factory import _create_llm
from app.services.base import AgentService
from langgraph.graph import END, START, StateGraph

logger = logging.getLogger(__name__)


class HAgentService(AgentService):
    """
    LangGraph implementation.

    Current graph::

        START → process → respond → END

    The process node delegates to workflow.py for complex processing.
    LLM is created via singleton _create_llm() when needed.
    """

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.process_graph = build_process_graph(settings)
        self.graph = self._build_graph()

    # ── Graph Construction ───────────────────────────────────────────

    def _build_graph(self) -> StateGraph:
        """
        Build the LangGraph workflow.

        Currently: START → process → respond → END
        Minimal template — add nodes / edges as needed.
        """
        builder = StateGraph(HAgentState)

        # Nodes
        builder.add_node("process", self._process_node)
        builder.add_node("respond", self._respond_node)

        # Edges
        builder.add_edge(START, "process")
        builder.add_edge("process", "respond")
        builder.add_edge("respond", END)

        return builder.compile()

    # ── Node Implementations ─────────────────────────────────────────

    async def _process_node(self, state: HAgentState) -> dict:
        """
        Node 1 — Delegate to the process workflow graph.

        The actual processing logic (including LLM calls) is handled
        in the separate process graph defined in workflow.py.
        """
        logger.info(
            "Process node executing",
            extra={"message_length": len(state["message"])},
        )

        # Invoke the separate process graph
        metadata = dict(state.get("metadata") or {})
        metadata["current_message"] = state["message"]
        if "history" not in metadata and state.get("history"):
            metadata["history"] = state.get("history")

        process_state: ProcessState = {
            "messages": [],
            "metadata": metadata,
        }

        result = await self.process_graph.ainvoke(process_state)

        return {
            "processed_message": result.get("processed_message", state["message"]),
            "metadata": result.get("metadata", {}),
        }

    async def _respond_node(self, state: HAgentState) -> dict:
        """
        Node 2 — Read state and return the final response.

        This node simply extracts the response from metadata
        that was populated by the process graph.

        Extend here for:
            - Output validation / guardrails
            - Response formatting
            - Post-processing
        """
        metadata = state.get("metadata", {})

        response_content = metadata.get("response_content", "")
        model_name = metadata.get("model", "unknown")
        usage = metadata.get("usage", {})

        logger.info(
            "Respond node executing",
            extra={"response_length": len(response_content)},
        )

        return {
            "response": response_content,
            "model": model_name,
            "metadata": {"usage": usage},
        }

    # ── AgentService Interface ───────────────────────────────────────

    async def invoke(self, message: str, **kwargs: Any) -> dict:
        """Run the full graph and return the complete result."""
        start = time.perf_counter()

        logger.info(
            "Agent invoke started",
            extra={"message_length": len(message)},
        )

        try:
            initial_state: HAgentState = {
                "message": message,
                "processed_message": "",
                "response": "",
                "model": "",
                "metadata": dict(kwargs or {}),
            }

            result = await self.graph.ainvoke(initial_state)
            latency_ms = (time.perf_counter() - start) * 1000

            logger.info(
                "Agent invoke completed",
                extra={"latency_ms": f"{latency_ms:.1f}"},
            )

            return {
                "answer": result["response"],
                "model": result.get("model", "unknown"),
                "usage": result.get("metadata", {}).get("usage"),
                "latency_ms": round(latency_ms, 1),
            }

        except Exception as exc:
            latency_ms = (time.perf_counter() - start) * 1000
            logger.error(
                "Agent invoke failed",
                extra={
                    "latency_ms": f"{latency_ms:.1f}",
                    "error": str(exc),
                },
            )
            raise

    async def stream(self, message: str, **kwargs: Any) -> AsyncIterator[str]:
        """Stream tokens directly from the LLM with prompt context & request params."""
        start = time.perf_counter()

        logger.info(
            "Agent stream started",
            extra={"message_length": len(message)},
        )

        history = kwargs.get("history") or []
        model = kwargs.get("model")
        temperature = kwargs.get("temperature")
        product_model = kwargs.get("product_model")

        # Get LLM instance via factory with overrides
        llm = _create_llm(self.settings, model=model, temperature=temperature)

        # Build prompt context matching the graph's prepare_context_node
        from app.services.agents.graph.workflow import _build_system_instruction
        from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

        prompt_messages = [
            SystemMessage(content=_build_system_instruction(product_model))
        ]
        for item in history:
            role = item.get("role")
            content = item.get("content", "")
            if not content:
                continue
            if role == "user":
                prompt_messages.append(HumanMessage(content=content))
            elif role == "assistant":
                prompt_messages.append(AIMessage(content=content))

        prompt_messages.append(HumanMessage(content=message))

        async for chunk in llm.astream(prompt_messages):
            if chunk.content:
                yield chunk.content

        latency_ms = (time.perf_counter() - start) * 1000
        logger.info(
            "Agent stream completed",
            extra={"latency_ms": f"{latency_ms:.1f}"},
        )
