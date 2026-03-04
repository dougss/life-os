"""Finance agent graph."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain.agents import create_agent

from src.agents.finance.tools import (
    analyze_investment_allocation,
    create_financial_goal,
    get_credit_card_summary,
    get_investment_portfolio,
    get_monthly_summary,
    get_net_worth,
    get_spending_by_category,
    get_spending_trend,
    get_subscriptions_summary,
    snapshot_net_worth,
    suggest_budget_adjustment,
)
from src.shared.models import get_model


def build_finance_agent(model_config: dict, checkpointer: Any = None) -> Any:
    """Build the Finance agent from config dict.

    Args:
        model_config: Dict with keys: name, provider, temperature, etc.
        checkpointer: Optional LangGraph checkpointer for session persistence.

    Returns:
        Compiled LangGraph agent ready to invoke.
    """
    model = get_model(model_config)
    prompt = Path("prompts/finance.md").read_text()

    tools = [
        # finAI read tools
        get_monthly_summary,
        get_spending_by_category,
        get_credit_card_summary,
        get_investment_portfolio,
        get_subscriptions_summary,
        get_spending_trend,
        # Life OS tools
        create_financial_goal,
        get_net_worth,
        snapshot_net_worth,
        suggest_budget_adjustment,
        analyze_investment_allocation,
    ]

    kwargs: dict[str, Any] = {
        "model": model,
        "tools": tools,
        "system_prompt": prompt,
    }
    if checkpointer is not None:
        kwargs["checkpointer"] = checkpointer

    return create_agent(**kwargs)


def create_graph() -> Any:
    """Zero-arg factory for langgraph dev / langgraph.json entry point.

    Reads model config from configs/agents/finance.yaml at call time.
    """
    from src.shared.config_loader import load_agent_config

    config = load_agent_config(Path("configs/agents/finance.yaml"))
    return build_finance_agent(config.model.model_dump())
