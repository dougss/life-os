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


# ---------------------------------------------------------------------------
# thread_id propagation and error handling
# ---------------------------------------------------------------------------

def test_make_tool_passes_config_to_graph(configs_dir):
    from src.agents.registry import AgentRegistry

    registry = AgentRegistry(configs_dir=configs_dir / "configs" / "agents")
    registry.discover()

    mock_graph = MagicMock()
    mock_graph.invoke.return_value = {"messages": [MagicMock(content="ok")]}
    registry.register_graph("alpha", mock_graph)

    tool = registry.make_tool("alpha")
    tool.invoke({"query": "test"}, config={"configurable": {"thread_id": "t1"}})

    call_kwargs = mock_graph.invoke.call_args
    passed_config = call_kwargs.kwargs.get("config") or call_kwargs.args[1]
    assert passed_config["configurable"]["thread_id"] == "t1:alpha"


def test_make_tool_handles_graph_error(configs_dir):
    from src.agents.registry import AgentRegistry

    registry = AgentRegistry(configs_dir=configs_dir / "configs" / "agents")
    registry.discover()

    mock_graph = MagicMock()
    mock_graph.invoke.side_effect = RuntimeError("connection refused")
    registry.register_graph("alpha", mock_graph)

    tool = registry.make_tool("alpha")
    result = tool.invoke({"query": "test"})

    assert isinstance(result, str)
    assert "alpha" in result
    assert "connection refused" in result


def test_make_tool_handles_empty_messages(configs_dir):
    from src.agents.registry import AgentRegistry

    registry = AgentRegistry(configs_dir=configs_dir / "configs" / "agents")
    registry.discover()

    mock_graph = MagicMock()
    mock_graph.invoke.return_value = {"messages": []}
    registry.register_graph("alpha", mock_graph)

    tool = registry.make_tool("alpha")
    result = tool.invoke({"query": "test"})

    assert isinstance(result, str)  # must not raise


def test_make_tool_handles_tool_calls_only_response(configs_dir):
    from src.agents.registry import AgentRegistry

    registry = AgentRegistry(configs_dir=configs_dir / "configs" / "agents")
    registry.discover()

    # AIMessage with tool_calls but empty content
    ai_message = MagicMock()
    ai_message.content = ""
    ai_message.tool_calls = [{"name": "some_tool", "args": {}}]

    mock_graph = MagicMock()
    mock_graph.invoke.return_value = {"messages": [ai_message]}
    registry.register_graph("alpha", mock_graph)

    tool = registry.make_tool("alpha")
    result = tool.invoke({"query": "test"})

    assert isinstance(result, str)
    assert result  # must not be empty string
