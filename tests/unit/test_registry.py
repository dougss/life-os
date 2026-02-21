"""Unit tests for AgentRegistry."""
from __future__ import annotations

from pathlib import Path
from textwrap import dedent
from unittest.mock import MagicMock

import pytest


@pytest.fixture
def configs_dir(tmp_path: Path) -> Path:
    agents_dir = tmp_path / "configs" / "agents"
    agents_dir.mkdir(parents=True)

    (agents_dir / "alpha.yaml").write_text(dedent("""\
        name: "alpha"
        display_name: "Agent Alpha"
        description: "First test agent"
        model:
          name: "claude-sonnet-4-5-20250929"
          provider: "anthropic"
        prompt_file: "prompts/alpha.md"
        tools: []
    """))
    (agents_dir / "beta.yaml").write_text(dedent("""\
        name: "beta"
        display_name: "Agent Beta"
        description: "Second test agent"
        model:
          name: "claude-sonnet-4-5-20250929"
          provider: "anthropic"
        prompt_file: "prompts/beta.md"
        tools: []
    """))
    return tmp_path


def test_registry_discovers_agents(configs_dir):
    from src.agents.registry import AgentRegistry

    registry = AgentRegistry(configs_dir=configs_dir / "configs" / "agents")
    registry.discover()
    assert set(registry.list_agents()) == {"alpha", "beta"}


def test_registry_make_tool_returns_structured_tool(configs_dir):
    from src.agents.registry import AgentRegistry
    from langchain_core.tools import StructuredTool

    registry = AgentRegistry(configs_dir=configs_dir / "configs" / "agents")
    registry.discover()
    tool = registry.make_tool("alpha")
    assert isinstance(tool, StructuredTool)
    assert tool.name == "alpha"


def test_registry_tool_description_from_yaml(configs_dir):
    from src.agents.registry import AgentRegistry

    registry = AgentRegistry(configs_dir=configs_dir / "configs" / "agents")
    registry.discover()
    tool = registry.make_tool("alpha")
    assert "First test agent" in tool.description


def test_registry_stub_tool_invocation(configs_dir):
    from src.agents.registry import AgentRegistry

    registry = AgentRegistry(configs_dir=configs_dir / "configs" / "agents")
    registry.discover()
    tool = registry.make_tool("alpha")
    result = tool.invoke({"query": "hello"})
    assert "not implemented" in result.lower() or "alpha" in result.lower()


def test_registry_register_graph_replaces_stub(configs_dir):
    from src.agents.registry import AgentRegistry

    registry = AgentRegistry(configs_dir=configs_dir / "configs" / "agents")
    registry.discover()

    mock_graph = MagicMock()
    mock_graph.invoke.return_value = {"messages": [MagicMock(content="hello from alpha")]}
    registry.register_graph("alpha", mock_graph)

    tool = registry.make_tool("alpha")
    result = tool.invoke({"query": "test"})
    assert "hello from alpha" in result


def test_registry_unknown_agent_raises(configs_dir):
    from src.agents.registry import AgentRegistry

    registry = AgentRegistry(configs_dir=configs_dir / "configs" / "agents")
    registry.discover()

    with pytest.raises(KeyError):
        registry.make_tool("nonexistent")
