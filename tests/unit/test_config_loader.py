"""Unit tests for YAML config loader."""
from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest


@pytest.fixture
def tmp_agent_yaml(tmp_path: Path) -> Path:
    yaml_content = dedent("""\
        name: "test_agent"
        display_name: "Test Agent"
        description: "A test agent"
        model:
          name: "claude-sonnet-4-5-20250929"
          provider: "anthropic"
          temperature: 0.3
        prompt_file: "prompts/test.md"
        tools:
          - name: "do_thing"
            module: "src.agents.test.tools"
    """)
    f = tmp_path / "test_agent.yaml"
    f.write_text(yaml_content)
    return f


@pytest.fixture
def tmp_supervisor_yaml(tmp_path: Path) -> Path:
    yaml_content = dedent("""\
        name: "supervisor"
        model:
          name: "claude-opus-4-5-20251101"
          provider: "anthropic"
          temperature: 0.1
        prompt_file: "prompts/supervisor.md"
        agents:
          - "life_purpose"
          - "health_fitness"
    """)
    f = tmp_path / "supervisor.yaml"
    f.write_text(yaml_content)
    return f


def test_load_agent_config_returns_model(tmp_agent_yaml):
    from src.shared.config_loader import load_agent_config

    config = load_agent_config(tmp_agent_yaml)
    assert config.name == "test_agent"
    assert config.model.name == "claude-sonnet-4-5-20250929"
    assert config.model.provider == "anthropic"
    assert config.model.temperature == 0.3


def test_load_agent_config_tools(tmp_agent_yaml):
    from src.shared.config_loader import load_agent_config

    config = load_agent_config(tmp_agent_yaml)
    assert len(config.tools) == 1
    assert config.tools[0].name == "do_thing"
    assert config.tools[0].module == "src.agents.test.tools"


def test_load_agent_config_file_not_found():
    from src.shared.config_loader import load_agent_config

    with pytest.raises(FileNotFoundError):
        load_agent_config(Path("/nonexistent/agent.yaml"))


def test_load_supervisor_config(tmp_supervisor_yaml):
    from src.shared.config_loader import load_supervisor_config

    config = load_supervisor_config(tmp_supervisor_yaml)
    assert config.name == "supervisor"
    assert config.model.provider == "anthropic"
    assert "life_purpose" in config.agents


def test_model_config_defaults():
    from src.shared.config_loader import ModelConfig

    m = ModelConfig(name="gpt-4o", provider="openai")
    assert m.temperature == 0.3
    assert m.max_tokens is None
    assert m.base_url is None
