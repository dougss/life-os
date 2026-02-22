"""Unit tests for Human-in-the-Loop middleware configuration."""
from __future__ import annotations

import pytest

from src.shared.hitl import TOOLS_REQUIRING_CONFIRMATION, create_hitl_middleware


# ---------------------------------------------------------------------------
# TOOLS_REQUIRING_CONFIRMATION
# ---------------------------------------------------------------------------

class TestToolsRequiringConfirmation:
    def test_not_empty(self):
        assert len(TOOLS_REQUIRING_CONFIRMATION) > 0

    def test_contains_expected_tools(self):
        expected = {
            "create_goal",
            "create_reflection",
            "log_transaction",
            "update_holding",
            "create_financial_goal",
            "create_diet_plan",
        }
        assert TOOLS_REQUIRING_CONFIRMATION == expected

    def test_read_only_tools_not_included(self):
        read_only = {
            "list_goals",
            "search_reflections",
            "get_life_dashboard",
            "get_workout_history",
            "get_body_progress",
            "get_nutrition_summary",
            "get_health_dashboard",
            "get_monthly_summary",
            "get_portfolio_summary",
            "get_net_worth",
            "get_category_spending",
            "get_learning_progress",
            "get_subject_dashboard",
            "get_vocabulary_for_review",
            "suggest_workout",
            "suggest_budget_adjustment",
            "analyze_investment_allocation",
        }
        assert TOOLS_REQUIRING_CONFIRMATION.isdisjoint(read_only)


# ---------------------------------------------------------------------------
# create_hitl_middleware
# ---------------------------------------------------------------------------

class TestCreateHitlMiddleware:
    def test_returns_human_in_the_loop_middleware(self):
        from langchain.agents.middleware import HumanInTheLoopMiddleware

        middleware = create_hitl_middleware()
        assert isinstance(middleware, HumanInTheLoopMiddleware)

    def test_interrupt_on_keys_match_tools(self):
        middleware = create_hitl_middleware()
        assert set(middleware.interrupt_on.keys()) == TOOLS_REQUIRING_CONFIRMATION

    def test_all_tools_allow_approve_reject(self):
        middleware = create_hitl_middleware()
        for tool_name, config in middleware.interrupt_on.items():
            decisions = config["allowed_decisions"]
            assert "approve" in decisions, f"{tool_name} missing 'approve'"
            assert "reject" in decisions, f"{tool_name} missing 'reject'"

    def test_tools_not_in_set_are_absent(self):
        middleware = create_hitl_middleware()
        assert "list_goals" not in middleware.interrupt_on
        assert "get_net_worth" not in middleware.interrupt_on
        assert "get_workout_history" not in middleware.interrupt_on


# ---------------------------------------------------------------------------
# Integration with create_agent_from_config
# ---------------------------------------------------------------------------

class TestMiddlewareIntegration:
    def test_create_agent_from_config_accepts_middleware(self):
        from unittest.mock import MagicMock, patch

        from src.agents.base import create_agent_from_config

        middleware = [create_hitl_middleware()]
        mock_model = MagicMock()

        with patch("src.agents.base.create_agent") as mock_create:
            mock_create.return_value = MagicMock()
            create_agent_from_config(
                model=mock_model,
                tools=[],
                system_prompt="test",
                middleware=middleware,
            )
            mock_create.assert_called_once()
            call_kwargs = mock_create.call_args
            assert call_kwargs.kwargs.get("middleware") is middleware

    def test_create_agent_from_config_omits_middleware_when_none(self):
        from unittest.mock import MagicMock, patch

        from src.agents.base import create_agent_from_config

        with patch("src.agents.base.create_agent") as mock_create:
            mock_create.return_value = MagicMock()
            create_agent_from_config(
                model=MagicMock(),
                tools=[],
                system_prompt="test",
            )
            call_kwargs = mock_create.call_args
            assert "middleware" not in call_kwargs.kwargs

    def test_bootstrap_agent_passes_middleware(self):
        from pathlib import Path
        from unittest.mock import MagicMock, patch

        from langchain.agents.middleware import HumanInTheLoopMiddleware

        from src.agents.bootstrap import bootstrap_agent
        from src.agents.registry import AgentRegistry
        from src.shared.config_loader import AgentConfig, ModelConfig

        config = AgentConfig(
            name="test_agent",
            display_name="Test",
            model=ModelConfig(name="openai:gpt-4o-mini", provider="openai", temperature=0.0),
            prompt_file="prompts/supervisor.md",
            tools=[],
        )
        registry = AgentRegistry(configs_dir=Path("configs/agents"))
        captured: dict = {}

        def capture(model, tools, prompt, checkpointer=None, store=None, middleware=None):
            captured["middleware"] = middleware
            return MagicMock()

        with (
            patch("src.agents.bootstrap.get_model", return_value=MagicMock()),
            patch("src.agents.bootstrap.create_agent_from_config", side_effect=capture),
            patch("pathlib.Path.read_text", return_value="You are an agent."),
        ):
            bootstrap_agent(config, registry)

        assert captured["middleware"] is not None
        assert len(captured["middleware"]) == 1
        assert isinstance(captured["middleware"][0], HumanInTheLoopMiddleware)
