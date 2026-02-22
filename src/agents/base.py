"""Base factory for creating agents from YAML config."""
from __future__ import annotations

from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool

from langchain.agents import create_agent


def create_agent_from_config(
    model: BaseChatModel,
    tools: list[BaseTool],
    system_prompt: str,
    checkpointer: Any = None,
    store: Any = None,
    middleware: list[Any] | None = None,
) -> Any:
    """Create a compiled LangGraph agent from config components.

    Args:
        model: Instantiated BaseChatModel.
        tools: List of LangChain tools.
        system_prompt: System prompt string.
        checkpointer: Optional LangGraph checkpointer.
        store: Optional LangGraph BaseStore for cross-thread memory.
        middleware: Optional list of AgentMiddleware (e.g. HumanInTheLoopMiddleware).

    Returns:
        Compiled LangGraph agent.
    """
    kwargs: dict[str, Any] = {
        "model": model,
        "tools": tools,
        "system_prompt": system_prompt,
    }
    if checkpointer is not None:
        kwargs["checkpointer"] = checkpointer
    if store is not None:
        kwargs["store"] = store
    if middleware:
        kwargs["middleware"] = middleware
    return create_agent(**kwargs)
