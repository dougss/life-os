"""AgentRegistry — discovers agent configs and wraps graphs as LangChain tools."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from src.shared.config_loader import AgentConfig, load_agent_config


class _AgentQuery(BaseModel):
    query: str = Field(description="The user's request to forward to this agent.")


class AgentRegistry:
    """Discovers YAML agent configs and exposes them as LangChain StructuredTools."""

    def __init__(self, configs_dir: Path | str) -> None:
        self._configs_dir = Path(configs_dir)
        self._configs: dict[str, AgentConfig] = {}
        self._graphs: dict[str, Any] = {}

    def discover(self) -> None:
        """Load all *.yaml files from the configs directory."""
        for path in sorted(self._configs_dir.glob("*.yaml")):
            config = load_agent_config(path)
            self._configs[config.name] = config

    def list_agents(self) -> list[str]:
        return list(self._configs.keys())

    def register_graph(self, name: str, graph: Any) -> None:
        """Register a compiled LangGraph graph for an agent."""
        self._graphs[name] = graph

    def make_tool(self, name: str) -> StructuredTool:
        """Return a StructuredTool that delegates to the agent graph."""
        if name not in self._configs:
            raise KeyError(f"Agent '{name}' not found. Available: {list(self._configs)}")

        config = self._configs[name]
        graph = self._graphs.get(name)

        def _invoke(query: str) -> str:
            if graph is None:
                return f"Agent '{name}' is not implemented yet."
            result = graph.invoke({"messages": [{"role": "user", "content": query}]})
            messages = result.get("messages", [])
            if messages:
                last = messages[-1]
                return last.content if hasattr(last, "content") else str(last)
            return ""

        return StructuredTool.from_function(
            func=_invoke,
            name=name,
            description=config.description or f"Delegate to the {config.display_name or name} agent.",
            args_schema=_AgentQuery,
        )
