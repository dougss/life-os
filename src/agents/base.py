"""Base factory for creating agents from YAML config."""
from __future__ import annotations

from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool

try:
    from langchain.agents import create_agent
except ImportError:
    from langgraph.prebuilt import create_react_agent as create_agent  # type: ignore[no-redef]


def create_agent_from_config(
    model: BaseChatModel,
    tools: list[BaseTool],
    system_prompt: str,
    checkpointer: Any = None,
) -> Any:
    """Create a compiled LangGraph agent from config components.

    Args:
        model: Instantiated BaseChatModel.
        tools: List of LangChain tools.
        system_prompt: System prompt string.
        checkpointer: Optional LangGraph checkpointer.

    Returns:
        Compiled LangGraph agent.
    """
    kwargs: dict[str, Any] = {
        "model": model,
        "tools": tools,
        "prompt": system_prompt,
    }
    if checkpointer is not None:
        kwargs["checkpointer"] = checkpointer
    return create_agent(**kwargs)
