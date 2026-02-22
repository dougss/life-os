"""Unit tests for the supervisor graph builder."""
from __future__ import annotations

from pathlib import Path
from textwrap import dedent
from unittest.mock import MagicMock, patch

import pytest


@pytest.fixture
def supervisor_yaml(tmp_path: Path) -> Path:
    f = tmp_path / "supervisor.yaml"
    f.write_text(dedent("""\
        name: "supervisor"
        model:
          name: "claude-opus-4-5-20251101"
          provider: "anthropic"
          temperature: 0.1
        prompt_file: "prompts/supervisor.md"
        agents:
          - "alpha"
          - "beta"
    """))
    return f


@pytest.fixture
def mock_registry():
    registry = MagicMock()
    tool_alpha = MagicMock()
    tool_alpha.name = "alpha"
    tool_beta = MagicMock()
    tool_beta.name = "beta"
    registry.make_tool.side_effect = lambda name: {"alpha": tool_alpha, "beta": tool_beta}[name]
    return registry


def test_build_supervisor_returns_compiled_graph(supervisor_yaml, mock_registry):
    mock_model = MagicMock()
    mock_compiled = MagicMock()

    with (
        patch("src.shared.models.init_chat_model", return_value=mock_model),
        patch("src.supervisor.graph._create_agent", return_value=mock_compiled),
        patch("builtins.open", side_effect=lambda *a, **k: _fake_open(*a, **k)),
    ):
        from src.supervisor.graph import build_supervisor

        result = build_supervisor(mock_registry, supervisor_yaml)
    assert result is mock_compiled


def test_build_supervisor_passes_agent_tools(supervisor_yaml, mock_registry):
    mock_model = MagicMock()
    mock_compiled = MagicMock()

    captured_tools = []

    def capture_create_agent(model, tools, **kwargs):
        captured_tools.extend(tools)
        return mock_compiled

    with (
        patch("src.shared.models.init_chat_model", return_value=mock_model),
        patch("src.supervisor.graph._create_agent", side_effect=capture_create_agent),
        patch("builtins.open", side_effect=lambda *a, **k: _fake_open(*a, **k)),
    ):
        from src.supervisor.graph import build_supervisor

        build_supervisor(mock_registry, supervisor_yaml)

    tool_names = [t.name for t in captured_tools]
    assert "alpha" in tool_names
    assert "beta" in tool_names
    assert "remember_fact" in tool_names
    assert "recall_memories" in tool_names


# ---------------------------------------------------------------------------
# Helper — fake file open for prompt_file
# ---------------------------------------------------------------------------
import io

def _fake_open(path, *args, **kwargs):
    if "supervisor.md" in str(path):
        return io.StringIO("You are the supervisor.")
    raise FileNotFoundError(path)
