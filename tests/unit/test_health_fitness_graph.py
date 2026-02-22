"""Unit tests for Health & Fitness agent graph builder."""
from __future__ import annotations

from unittest.mock import MagicMock, patch


def test_build_health_fitness_agent_creates_graph():
    mock_model = MagicMock()
    mock_graph = MagicMock()
    captured: dict = {}

    def capture_create_agent(model, tools, system_prompt, **kwargs):
        captured["tools"] = tools
        return mock_graph

    with (
        patch("src.agents.health_fitness.graph.get_model", return_value=mock_model),
        patch("src.agents.health_fitness.graph.create_agent", side_effect=capture_create_agent),
        patch("pathlib.Path.read_text", return_value="You are the Health & Fitness coach."),
    ):
        from src.agents.health_fitness.graph import build_health_fitness_agent

        result = build_health_fitness_agent({"name": "claude-sonnet-4-5", "provider": "anthropic"})

    assert result is mock_graph
    assert len(captured["tools"]) == 10
    tool_names = {t.name for t in captured["tools"]}
    assert tool_names == {
        "log_workout",
        "add_exercise_set",
        "get_workout_history",
        "log_body_measurement",
        "get_body_progress",
        "log_meal",
        "get_nutrition_summary",
        "create_diet_plan",
        "suggest_workout",
        "get_health_dashboard",
    }


def test_build_health_fitness_agent_passes_checkpointer():
    mock_checkpointer = MagicMock()
    captured: dict = {}

    def capture_create_agent(**kwargs):
        captured.update(kwargs)
        return MagicMock()

    with (
        patch("src.agents.health_fitness.graph.get_model", return_value=MagicMock()),
        patch("src.agents.health_fitness.graph.create_agent", side_effect=capture_create_agent),
        patch("pathlib.Path.read_text", return_value="You are the Health & Fitness coach."),
    ):
        from src.agents.health_fitness.graph import build_health_fitness_agent

        build_health_fitness_agent(
            {"name": "claude-sonnet-4-5", "provider": "anthropic"},
            checkpointer=mock_checkpointer,
        )

    assert captured.get("checkpointer") is mock_checkpointer


def test_build_health_fitness_agent_without_checkpointer_omits_kwarg():
    captured: dict = {}

    def capture_create_agent(**kwargs):
        captured.update(kwargs)
        return MagicMock()

    with (
        patch("src.agents.health_fitness.graph.get_model", return_value=MagicMock()),
        patch("src.agents.health_fitness.graph.create_agent", side_effect=capture_create_agent),
        patch("pathlib.Path.read_text", return_value="You are the Health & Fitness coach."),
    ):
        from src.agents.health_fitness.graph import build_health_fitness_agent

        build_health_fitness_agent({"name": "claude-sonnet-4-5", "provider": "anthropic"})

    assert "checkpointer" not in captured
