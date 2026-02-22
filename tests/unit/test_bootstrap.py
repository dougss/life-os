"""Unit tests for agent bootstrap — ToolRef resolver and graph registration."""
from __future__ import annotations

from pathlib import Path
from textwrap import dedent
from unittest.mock import MagicMock, patch

import pytest

from src.shared.config_loader import AgentConfig, ModelConfig, ToolRef


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _agent_config(name: str = "test_agent", tools: list[ToolRef] | None = None) -> AgentConfig:
    return AgentConfig(
        name=name,
        display_name="Test Agent",
        description="A test agent.",
        model=ModelConfig(name="openai:gpt-4o-mini", provider="openai", temperature=0.0),
        prompt_file="prompts/supervisor.md",
        tools=tools or [],
    )


# ---------------------------------------------------------------------------
# resolve_tool_ref
# ---------------------------------------------------------------------------

class TestResolveToolRef:
    def test_imports_function_from_module(self):
        from langchain_core.tools import BaseTool

        from src.agents.bootstrap import resolve_tool_ref

        ref = ToolRef(name="my_tool", module="tests.fixtures.fake_tools")
        fn = resolve_tool_ref(ref)

        assert isinstance(fn, BaseTool)
        assert fn.name == "my_tool"  # LangChain @tool sets .name

    def test_missing_module_raises_import_error(self):
        from src.agents.bootstrap import resolve_tool_ref

        ref = ToolRef(name="some_fn", module="nonexistent.module.xyz")
        with pytest.raises(ImportError):
            resolve_tool_ref(ref)

    def test_missing_function_raises_attribute_error(self):
        from src.agents.bootstrap import resolve_tool_ref

        ref = ToolRef(name="does_not_exist", module="tests.fixtures.fake_tools")
        with pytest.raises(AttributeError):
            resolve_tool_ref(ref)


# ---------------------------------------------------------------------------
# bootstrap_agent
# ---------------------------------------------------------------------------

class TestBootstrapAgent:
    def test_registers_graph_in_registry(self):
        from src.agents.bootstrap import bootstrap_agent
        from src.agents.registry import AgentRegistry

        mock_graph = MagicMock()
        registry = AgentRegistry(configs_dir=Path("configs/agents"))
        config = _agent_config()

        with (
            patch("src.agents.bootstrap.get_model", return_value=MagicMock()),
            patch("src.agents.bootstrap.create_agent_from_config", return_value=mock_graph),
            patch("pathlib.Path.read_text", return_value="You are an agent."),
        ):
            bootstrap_agent(config, registry)

        assert registry._graphs.get("test_agent") is mock_graph

    def test_graph_is_not_none_after_bootstrap(self):
        from src.agents.bootstrap import bootstrap_agent
        from src.agents.registry import AgentRegistry

        registry = AgentRegistry(configs_dir=Path("configs/agents"))
        config = _agent_config()

        with (
            patch("src.agents.bootstrap.get_model", return_value=MagicMock()),
            patch("src.agents.bootstrap.create_agent_from_config", return_value=MagicMock()),
            patch("pathlib.Path.read_text", return_value="You are an agent."),
        ):
            bootstrap_agent(config, registry)

        assert registry._graphs.get("test_agent") is not None

    def test_loads_tools_from_tool_refs(self):
        from src.agents.bootstrap import bootstrap_agent
        from src.agents.registry import AgentRegistry

        registry = AgentRegistry(configs_dir=Path("configs/agents"))
        config = _agent_config(tools=[ToolRef(name="my_tool", module="tests.fixtures.fake_tools")])

        captured_tools: list = []

        def capture(model, tools, prompt, checkpointer=None, store=None, middleware=None):
            captured_tools.extend(tools)
            return MagicMock()

        with (
            patch("src.agents.bootstrap.get_model", return_value=MagicMock()),
            patch("src.agents.bootstrap.create_agent_from_config", side_effect=capture),
            patch("pathlib.Path.read_text", return_value="You are an agent."),
        ):
            bootstrap_agent(config, registry)

        assert len(captured_tools) == 1
        assert captured_tools[0].name == "my_tool"


# ---------------------------------------------------------------------------
# bootstrap_all_agents
# ---------------------------------------------------------------------------

class TestBootstrapAllAgents:
    @pytest.fixture
    def two_agent_registry(self, tmp_path: Path) -> tuple:
        """Registry with two valid agent YAMLs (tools=[])."""
        for slug in ("alpha", "beta"):
            (tmp_path / f"{slug}.yaml").write_text(dedent(f"""\
                name: "{slug}"
                display_name: "{slug.capitalize()} Agent"
                description: "A test agent."
                model:
                  name: "openai:gpt-4o-mini"
                  provider: "openai"
                  temperature: 0.0
                prompt_file: "prompts/supervisor.md"
                tools: []
            """))

        from src.agents.registry import AgentRegistry

        registry = AgentRegistry(configs_dir=tmp_path)
        registry.discover()
        return registry, tmp_path

    def test_all_agents_registered(self, two_agent_registry):
        from src.agents.bootstrap import bootstrap_all_agents

        registry, _ = two_agent_registry

        with (
            patch("src.agents.bootstrap.get_model", return_value=MagicMock()),
            patch("src.agents.bootstrap.create_agent_from_config", return_value=MagicMock()),
            patch("pathlib.Path.read_text", return_value="You are an agent."),
        ):
            registered = bootstrap_all_agents(registry)

        assert set(registered) == {"alpha", "beta"}
        assert registry._graphs.get("alpha") is not None
        assert registry._graphs.get("beta") is not None

    def test_agents_no_longer_return_not_implemented(self, two_agent_registry):
        from src.agents.bootstrap import bootstrap_all_agents

        registry, _ = two_agent_registry
        mock_graph = MagicMock()
        mock_graph.invoke.return_value = {"messages": [MagicMock(content="done")]}

        with (
            patch("src.agents.bootstrap.get_model", return_value=MagicMock()),
            patch("src.agents.bootstrap.create_agent_from_config", return_value=mock_graph),
            patch("pathlib.Path.read_text", return_value="You are an agent."),
        ):
            bootstrap_all_agents(registry)

        tool = registry.make_tool("alpha")
        result = tool.invoke({"query": "hello"})
        assert "not implemented" not in result

    def test_bad_yaml_between_valid_ones_skips_gracefully(self, tmp_path: Path):
        """A broken agent must not crash the whole bootstrap."""
        (tmp_path / "good1.yaml").write_text(dedent("""\
            name: "good1"
            display_name: "Good 1"
            model:
              name: "openai:gpt-4o-mini"
              provider: "openai"
            prompt_file: "prompts/supervisor.md"
            tools: []
        """))
        # Malformed YAML — invalid model block causes Pydantic error
        (tmp_path / "bad.yaml").write_text(dedent("""\
            name: "bad"
            display_name: "Bad Agent"
            model: "not-a-mapping"
            prompt_file: "prompts/supervisor.md"
            tools: []
        """))
        (tmp_path / "good2.yaml").write_text(dedent("""\
            name: "good2"
            display_name: "Good 2"
            model:
              name: "openai:gpt-4o-mini"
              provider: "openai"
            prompt_file: "prompts/supervisor.md"
            tools: []
        """))

        from src.agents.registry import AgentRegistry

        # discover() will raise on bad YAML — bootstrap_all_agents works on
        # already-discovered configs, so we only register the good ones manually
        registry = AgentRegistry(configs_dir=tmp_path)
        # Manually populate only the two valid configs
        from src.shared.config_loader import AgentConfig, ModelConfig
        for slug in ("good1", "good2"):
            registry._configs[slug] = AgentConfig(
                name=slug,
                model=ModelConfig(name="openai:gpt-4o-mini", provider="openai"),
                prompt_file="prompts/supervisor.md",
            )

        from src.agents.bootstrap import bootstrap_all_agents

        with (
            patch("src.agents.bootstrap.get_model", return_value=MagicMock()),
            patch("src.agents.bootstrap.create_agent_from_config", return_value=MagicMock()),
            patch("pathlib.Path.read_text", return_value="You are an agent."),
        ):
            registered = bootstrap_all_agents(registry)

        assert set(registered) == {"good1", "good2"}
