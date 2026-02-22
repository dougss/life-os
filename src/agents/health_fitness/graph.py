"""Health & Fitness agent graph."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain.agents import create_agent

from src.agents.health_fitness.tools import (
    add_exercise_set,
    create_diet_plan,
    get_body_progress,
    get_health_dashboard,
    get_nutrition_summary,
    get_workout_history,
    log_body_measurement,
    log_meal,
    log_workout,
    suggest_workout,
)
from src.shared.models import get_model


def build_health_fitness_agent(model_config: dict, checkpointer: Any = None) -> Any:
    """Build the Health & Fitness agent from config dict.

    Args:
        model_config: Dict with keys: name, provider, temperature, etc.
        checkpointer: Optional LangGraph checkpointer for session persistence.

    Returns:
        Compiled LangGraph agent ready to invoke.
    """
    model = get_model(model_config)
    prompt = Path("prompts/health_fitness.md").read_text()

    tools = [
        log_workout,
        add_exercise_set,
        get_workout_history,
        log_body_measurement,
        get_body_progress,
        log_meal,
        get_nutrition_summary,
        create_diet_plan,
        suggest_workout,
        get_health_dashboard,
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

    Reads model config from configs/agents/health_fitness.yaml at call time.
    """
    from src.shared.config_loader import load_agent_config

    config = load_agent_config(Path("configs/agents/health_fitness.yaml"))
    return build_health_fitness_agent(config.model.model_dump())
