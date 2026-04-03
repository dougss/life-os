"""Unit tests for Finance agent graph builder."""
from __future__ import annotations

from unittest.mock import MagicMock, patch


def test_build_finance_agent_creates_graph():
    mock_model = MagicMock()
    mock_graph = MagicMock()
    captured: dict = {}

    def capture_create_agent(model, tools, system_prompt, **kwargs):
        captured["tools"] = tools
        return mock_graph

    with (
        patch("src.agents.finance.graph.get_model", return_value=mock_model),
        patch("src.agents.finance.graph.create_agent", side_effect=capture_create_agent),
        patch("pathlib.Path.read_text", return_value="You are the Finance coach."),
    ):
        from src.agents.finance.graph import build_finance_agent

        result = build_finance_agent({"name": "claude-sonnet-4-5", "provider": "anthropic"})

    assert result is mock_graph
    assert len(captured["tools"]) == 11
    tool_names = {t.name for t in captured["tools"]}
    assert tool_names == {
        "get_monthly_summary",
        "get_spending_by_category",
        "get_credit_card_summary",
        "get_investment_portfolio",
        "get_subscriptions_summary",
        "get_spending_trend",
        "create_financial_goal",
        "get_net_worth",
        "snapshot_net_worth",
        "suggest_budget_adjustment",
        "analyze_investment_allocation",
    }


def test_build_finance_agent_passes_checkpointer():
    mock_checkpointer = MagicMock()
    captured: dict = {}

    def capture_create_agent(**kwargs):
        captured.update(kwargs)
        return MagicMock()

    with (
        patch("src.agents.finance.graph.get_model", return_value=MagicMock()),
        patch("src.agents.finance.graph.create_agent", side_effect=capture_create_agent),
        patch("pathlib.Path.read_text", return_value="You are the Finance coach."),
    ):
        from src.agents.finance.graph import build_finance_agent

        build_finance_agent(
            {"name": "claude-sonnet-4-5", "provider": "anthropic"},
            checkpointer=mock_checkpointer,
        )

    assert captured.get("checkpointer") is mock_checkpointer


def test_build_finance_agent_without_checkpointer_omits_kwarg():
    captured: dict = {}

    def capture_create_agent(**kwargs):
        captured.update(kwargs)
        return MagicMock()

    with (
        patch("src.agents.finance.graph.get_model", return_value=MagicMock()),
        patch("src.agents.finance.graph.create_agent", side_effect=capture_create_agent),
        patch("pathlib.Path.read_text", return_value="You are the Finance coach."),
    ):
        from src.agents.finance.graph import build_finance_agent

        build_finance_agent({"name": "claude-sonnet-4-5", "provider": "anthropic"})

    assert "checkpointer" not in captured
