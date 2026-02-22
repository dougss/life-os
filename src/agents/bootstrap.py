"""Bootstrap — resolve ToolRefs, build agents, register graphs."""
from __future__ import annotations

import importlib
import logging
from pathlib import Path
from typing import Any

from src.agents.base import create_agent_from_config
from src.agents.registry import AgentRegistry
from src.shared.config_loader import AgentConfig, ToolRef
from src.shared.hitl import create_hitl_middleware
from src.shared.models import get_model

logger = logging.getLogger(__name__)


def resolve_tool_ref(ref: ToolRef) -> Any:
    """Import a tool function from a ToolRef (module + name).

    Raises:
        ImportError: If the module cannot be imported.
        AttributeError: If the name does not exist in the module.
    """
    module = importlib.import_module(ref.module)
    if not hasattr(module, ref.name):
        raise AttributeError(
            f"Module '{ref.module}' has no attribute '{ref.name}'"
        )
    return getattr(module, ref.name)


def bootstrap_agent(
    config: AgentConfig,
    registry: AgentRegistry,
    checkpointer: Any = None,
    store: Any = None,
) -> None:
    """Build an agent from config and register it in the registry.

    Tool resolution failures are logged as warnings and skipped.
    Missing prompt file is logged as warning and defaults to empty string.
    """
    model = get_model(config.model.model_dump())

    tools = []
    for ref in config.tools:
        try:
            tools.append(resolve_tool_ref(ref))
        except (ImportError, AttributeError) as exc:
            logger.warning("Skipping tool %s.%s: %s", ref.module, ref.name, exc)

    prompt = ""
    try:
        prompt = Path(config.prompt_file).read_text()
    except FileNotFoundError:
        logger.warning("Prompt file not found: %s", config.prompt_file)

    middleware = [create_hitl_middleware()]
    graph = create_agent_from_config(
        model, tools, prompt, checkpointer, store=store, middleware=middleware,
    )
    registry.register_graph(config.name, graph)


def bootstrap_all_agents(
    registry: AgentRegistry,
    checkpointer: Any = None,
    store: Any = None,
) -> list[str]:
    """Bootstrap all discovered agents.

    Agents that fail during bootstrap are logged and skipped gracefully.

    Returns:
        List of successfully registered agent names.
    """
    registered: list[str] = []
    for name in registry.list_agents():
        config = registry.get_config(name)
        try:
            bootstrap_agent(config, registry, checkpointer, store=store)
            registered.append(name)
        except Exception:
            logger.exception("Failed to bootstrap agent '%s'", name)
    return registered
