"""Supervisor graph — orchestrates specialized agents as tools."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain.agents import create_agent as _create_agent

from src.agents.registry import AgentRegistry
from src.shared.config_loader import load_supervisor_config
from src.shared.memory_tools import recall_memories, remember_fact
from src.shared.models import get_model


def build_supervisor(
    registry: AgentRegistry,
    config_path: Path | str = Path("configs/supervisor.yaml"),
    checkpointer: Any = None,
    store: Any = None,
) -> Any:
    """Build and compile the supervisor agent.

    Args:
        registry: Populated AgentRegistry with at least the agent tools needed.
        config_path: Path to supervisor.yaml.
        checkpointer: Optional LangGraph checkpointer for persistence.
        store: Optional LangGraph BaseStore for cross-thread memory.

    Returns:
        Compiled LangGraph supervisor agent.
    """
    config = load_supervisor_config(Path(config_path))
    model = get_model(config.model.model_dump())
    system_prompt = Path(config.prompt_file).read_text()

    agent_tools = [registry.make_tool(name) for name in config.agents]
    memory_tools = [remember_fact, recall_memories]
    tools = agent_tools + memory_tools

    kwargs: dict[str, Any] = {
        "model": model,
        "tools": tools,
        "system_prompt": system_prompt,
    }
    if checkpointer is not None:
        kwargs["checkpointer"] = checkpointer
    if store is not None:
        kwargs["store"] = store

    return _create_agent(**kwargs)
