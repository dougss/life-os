"""Unit tests for Life Purpose agent graph builder."""
from __future__ import annotations

from unittest.mock import MagicMock, patch


def test_build_life_purpose_agent_creates_graph():
    mock_model = MagicMock()
    mock_graph = MagicMock()
    captured: dict = {}

    def capture_create_agent(model, tools, system_prompt, **kwargs):
        captured["tools"] = tools
        return mock_graph

    with (
        patch("src.agents.life_purpose.graph.get_model", return_value=mock_model),
        patch("src.agents.life_purpose.graph.create_agent", side_effect=capture_create_agent),
        patch("pathlib.Path.read_text", return_value="You are the Life Purpose coach."),
    ):
        from src.agents.life_purpose.graph import build_life_purpose_agent

        result = build_life_purpose_agent({"name": "claude-sonnet-4-5", "provider": "anthropic"})

    assert result is mock_graph
    assert len(captured["tools"]) == 8
    tool_names = {t.name for t in captured["tools"]}
    assert "create_goal" in tool_names
    assert "list_goals" in tool_names
    assert "update_goal_progress" in tool_names
    assert "add_milestone" in tool_names
    assert "complete_milestone" in tool_names
    assert "create_reflection" in tool_names
    assert "search_reflections" in tool_names
    assert "get_life_dashboard" in tool_names


def test_build_life_purpose_agent_passes_checkpointer():
    mock_checkpointer = MagicMock()
    captured: dict = {}

    def capture_create_agent(**kwargs):
        captured.update(kwargs)
        return MagicMock()

    with (
        patch("src.agents.life_purpose.graph.get_model", return_value=MagicMock()),
        patch("src.agents.life_purpose.graph.create_agent", side_effect=capture_create_agent),
        patch("pathlib.Path.read_text", return_value="You are the Life Purpose coach."),
    ):
        from src.agents.life_purpose.graph import build_life_purpose_agent

        build_life_purpose_agent(
            {"name": "claude-sonnet-4-5", "provider": "anthropic"},
            checkpointer=mock_checkpointer,
        )

    assert captured.get("checkpointer") is mock_checkpointer


def test_build_life_purpose_agent_without_checkpointer_omits_kwarg():
    captured: dict = {}

    def capture_create_agent(**kwargs):
        captured.update(kwargs)
        return MagicMock()

    with (
        patch("src.agents.life_purpose.graph.get_model", return_value=MagicMock()),
        patch("src.agents.life_purpose.graph.create_agent", side_effect=capture_create_agent),
        patch("pathlib.Path.read_text", return_value="You are the Life Purpose coach."),
    ):
        from src.agents.life_purpose.graph import build_life_purpose_agent

        build_life_purpose_agent({"name": "claude-sonnet-4-5", "provider": "anthropic"})

    assert "checkpointer" not in captured
