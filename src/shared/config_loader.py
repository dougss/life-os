"""YAML config loader with Pydantic v2 validation."""
from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel


class ModelConfig(BaseModel):
    name: str
    provider: str
    temperature: float = 0.3
    max_tokens: int | None = None
    base_url: str | None = None


class ToolRef(BaseModel):
    name: str
    module: str


class AgentConfig(BaseModel):
    name: str
    display_name: str = ""
    description: str = ""
    model: ModelConfig
    prompt_file: str
    tools: list[ToolRef] = []


class SupervisorConfig(BaseModel):
    name: str
    model: ModelConfig
    prompt_file: str
    agents: list[str] = []


def load_agent_config(path: Path | str) -> AgentConfig:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Agent config not found: {path}")
    raw = yaml.safe_load(path.read_text())
    return AgentConfig.model_validate(raw)


def load_supervisor_config(path: Path | str) -> SupervisorConfig:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Supervisor config not found: {path}")
    raw = yaml.safe_load(path.read_text())
    return SupervisorConfig.model_validate(raw)
