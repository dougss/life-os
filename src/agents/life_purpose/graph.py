"""Life Purpose agent graph."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain.agents import create_agent

from src.agents.life_purpose.tools import (
    add_milestone,
    complete_milestone,
    create_goal,
    create_reflection,
    get_life_dashboard,
    list_goals,
    search_reflections,
    update_goal_progress,
)
from src.shared.models import get_model


def build_life_purpose_agent(model_config: dict, checkpointer: Any = None) -> Any:
    """Build the Life Purpose agent from config dict.

    Args:
        model_config: Dict with keys: name, provider, temperature, etc.
        checkpointer: Optional LangGraph checkpointer for session persistence.

    Returns:
        Compiled LangGraph agent ready to invoke.
    """
    model = get_model(model_config)
    prompt = Path("prompts/life_purpose.md").read_text()

    tools = [
        create_goal,
        list_goals,
        update_goal_progress,
        add_milestone,
        complete_milestone,
        create_reflection,
        search_reflections,
        get_life_dashboard,
    ]

    kwargs: dict[str, Any] = {
        "model": model,
        "tools": tools,
        "system_prompt": prompt,
    }
    if checkpointer is not None:
        kwargs["checkpointer"] = checkpointer

    return create_agent(**kwargs)


def create_graph() -> Any:
    """Zero-arg factory for langgraph dev / langgraph.json entry point.

    Reads model config from configs/agents/life_purpose.yaml at call time.
    """
    from src.shared.config_loader import load_agent_config

    config = load_agent_config(Path("configs/agents/life_purpose.yaml"))
    return build_life_purpose_agent(config.model.model_dump())
