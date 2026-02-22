"""Teaching agent graph."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain.agents import create_agent

from src.agents.teaching.tools import (
    add_vocabulary,
    create_practice_exercise,
    end_study_session,
    get_learning_progress,
    get_subject_dashboard,
    get_vocabulary_for_review,
    start_study_session,
    submit_review_response,
    teach_topic,
)
from src.shared.models import get_model


def build_teaching_agent(model_config: dict, checkpointer: Any = None) -> Any:
    """Build the Teaching agent from config dict.

    Args:
        model_config: Dict with keys: name, provider, temperature, etc.
        checkpointer: Optional LangGraph checkpointer for session persistence.

    Returns:
        Compiled LangGraph agent ready to invoke.
    """
    model = get_model(model_config)
    prompt = Path("prompts/teaching.md").read_text()

    tools = [
        start_study_session,
        end_study_session,
        get_vocabulary_for_review,
        submit_review_response,
        add_vocabulary,
        teach_topic,
        create_practice_exercise,
        get_learning_progress,
        get_subject_dashboard,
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

    Reads model config from configs/agents/teaching.yaml at call time.
    """
    from src.shared.config_loader import load_agent_config

    config = load_agent_config(Path("configs/agents/teaching.yaml"))
    return build_teaching_agent(config.model.model_dump())
