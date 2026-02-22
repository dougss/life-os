"""Unit tests for Teaching agent graph builder."""
from __future__ import annotations

from unittest.mock import MagicMock, patch


def test_build_teaching_agent_creates_graph():
    mock_model = MagicMock()
    mock_graph = MagicMock()
    captured: dict = {}

    def capture_create_agent(model, tools, system_prompt, **kwargs):
        captured["tools"] = tools
        return mock_graph

    with (
        patch("src.agents.teaching.graph.get_model", return_value=mock_model),
        patch("src.agents.teaching.graph.create_agent", side_effect=capture_create_agent),
        patch("pathlib.Path.read_text", return_value="You are the Teaching agent."),
    ):
        from src.agents.teaching.graph import build_teaching_agent

        result = build_teaching_agent({"name": "claude-sonnet-4-5", "provider": "anthropic"})

    assert result is mock_graph
    assert len(captured["tools"]) == 9
    tool_names = {t.name for t in captured["tools"]}
    assert tool_names == {
        "start_study_session",
        "end_study_session",
        "get_vocabulary_for_review",
        "submit_review_response",
        "add_vocabulary",
        "teach_topic",
        "create_practice_exercise",
        "get_learning_progress",
        "get_subject_dashboard",
    }


def test_build_teaching_agent_passes_checkpointer():
    mock_checkpointer = MagicMock()
    captured: dict = {}

    def capture_create_agent(**kwargs):
        captured.update(kwargs)
        return MagicMock()

    with (
        patch("src.agents.teaching.graph.get_model", return_value=MagicMock()),
        patch("src.agents.teaching.graph.create_agent", side_effect=capture_create_agent),
        patch("pathlib.Path.read_text", return_value="You are the Teaching agent."),
    ):
        from src.agents.teaching.graph import build_teaching_agent

        build_teaching_agent(
            {"name": "claude-sonnet-4-5", "provider": "anthropic"},
            checkpointer=mock_checkpointer,
        )

    assert captured.get("checkpointer") is mock_checkpointer


def test_build_teaching_agent_without_checkpointer_omits_kwarg():
    captured: dict = {}

    def capture_create_agent(**kwargs):
        captured.update(kwargs)
        return MagicMock()

    with (
        patch("src.agents.teaching.graph.get_model", return_value=MagicMock()),
        patch("src.agents.teaching.graph.create_agent", side_effect=capture_create_agent),
        patch("pathlib.Path.read_text", return_value="You are the Teaching agent."),
    ):
        from src.agents.teaching.graph import build_teaching_agent

        build_teaching_agent({"name": "claude-sonnet-4-5", "provider": "anthropic"})

    assert "checkpointer" not in captured
