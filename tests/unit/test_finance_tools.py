"""Unit tests for Finance agent tools — mocked database.

Tests cover both finAI read tools and Life OS write tools.
"""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

FAKE_GOAL_ID = str(uuid.uuid4())
FAKE_SNAPSHOT_ID = str(uuid.uuid4())
FAKE_USER_ID = str(uuid.uuid4())


# ---------------------------------------------------------------------------
# Helper — asyncpg-like Record row
# ---------------------------------------------------------------------------

def row(**kwargs):
    """Simulate an asyncpg Record (dict-like) for mock returns."""
    r = MagicMock()
    r.__getitem__ = lambda self, k: kwargs[k]
    r.get = lambda k, d=None: kwargs.get(k, d)
    return r


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_pool():
    """Life OS database pool (port 5432)."""
    pool = MagicMock()
    pool.fetchrow = AsyncMock()
    pool.fetch = AsyncMock()
    pool.execute = AsyncMock()
    pool.fetchval = AsyncMock()
    return pool


@pytest.fixture
def mock_finai_pool():
    """finAI database pool (port 5433)."""
    pool = MagicMock()
    pool.fetchrow = AsyncMock()
    pool.fetch = AsyncMock()
    pool.execute = AsyncMock()
    pool.fetchval = AsyncMock()
    return pool


@pytest.fixture(autouse=True)
def patch_pools(mock_pool, mock_finai_pool):
    with (
        patch("src.agents.finance.tools.get_pool", return_value=mock_pool),
        patch("src.agents.finance.tools.get_finai_pool", return_value=mock_finai_pool),
        patch("src.agents.finance.tools.get_finai_user_id", new_callable=AsyncMock, return_value=FAKE_USER_ID),
    ):
        yield {"life_os": mock_pool, "finai": mock_finai_pool}


# ---------------------------------------------------------------------------
# get_monthly_summary (finAI read)
# ---------------------------------------------------------------------------

class TestGetMonthlySummary:
    async def test_returns_summary(self, patch_pools):
        finai = patch_pools["finai"]
        finai.fetchrow.side_effect = [
            row(total=Decimal("7800"), cnt=15),     # expenses
            row(total=Decimal("12000"), cnt=2),     # income
            row(total=Decimal("7480")),              # prev expenses
            row(total=Decimal("12000")),              # prev income
        ]
        finai.fetch.return_value = [
            row(name="Moradia", color="#ff0000", total=Decimal("2500"), cnt=1),
            row(name="Alimentação", color="#00ff00", total=Decimal("1200"), cnt=8),
        ]

        from src.agents.finance.tools import get_monthly_summary

        result = await get_monthly_summary.ainvoke({"month": "2026-02"})

        assert "12,000.00" in result
        assert "7,800.00" in result
        assert "Moradia" in result
        assert "2026-02" in result

    async def test_rejects_invalid_format(self, patch_pools):
        from src.agents.finance.tools import get_monthly_summary

        result = await get_monthly_summary.ainvoke({"month": "02-2026"})

        assert "inválido" in result.lower() or "Formato" in result


# ---------------------------------------------------------------------------
# get_spending_by_category (finAI read)
# ---------------------------------------------------------------------------

class TestGetSpendingByCategory:
    async def test_returns_categories(self, patch_pools):
        finai = patch_pools["finai"]
        finai.fetch.return_value = [
            row(name="Moradia", color="#ff0000", total=Decimal("2500"), cnt=1),
            row(name="Alimentação", color="#00ff00", total=Decimal("1200"), cnt=8),
        ]
        finai.fetchrow.return_value = row(total=Decimal("0"), cnt=0)  # uncategorized

        from src.agents.finance.tools import get_spending_by_category

        result = await get_spending_by_category.ainvoke({"month": "2026-02"})

        assert "Moradia" in result
        assert "Alimentação" in result
        assert "2,500" in result

    async def test_returns_empty_message(self, patch_pools):
        finai = patch_pools["finai"]
        finai.fetch.return_value = []

        from src.agents.finance.tools import get_spending_by_category

        result = await get_spending_by_category.ainvoke({"month": "2026-02"})

        assert "Nenhuma" in result


# ---------------------------------------------------------------------------
# get_credit_card_summary (finAI read)
# ---------------------------------------------------------------------------

class TestGetCreditCardSummary:
    async def test_returns_invoices(self, patch_pools):
        finai = patch_pools["finai"]
        finai.fetch.side_effect = [
            [  # invoices
                row(card_name="Nubank", amount=Decimal("3200"), paid=False),
                row(card_name="Itaú", amount=Decimal("1800"), paid=True),
            ],
            [  # transactions by card
                row(card_name="Nubank", cnt=12, total=Decimal("3200")),
            ],
        ]

        from src.agents.finance.tools import get_credit_card_summary

        result = await get_credit_card_summary.ainvoke({"month": "2026-02"})

        assert "Nubank" in result
        assert "3,200" in result
        assert "Pendente" in result
        assert "Pago" in result

    async def test_returns_empty(self, patch_pools):
        finai = patch_pools["finai"]
        finai.fetch.return_value = []

        from src.agents.finance.tools import get_credit_card_summary

        result = await get_credit_card_summary.ainvoke({"month": "2026-02"})

        assert "Nenhuma" in result


# ---------------------------------------------------------------------------
# get_investment_portfolio (finAI read)
# ---------------------------------------------------------------------------

class TestGetInvestmentPortfolio:
    async def test_returns_portfolio(self, patch_pools):
        finai = patch_pools["finai"]
        # View attempt fails, fallback to direct query
        finai.fetch.side_effect = [
            Exception("relation does not exist"),  # view
            [  # direct query
                row(name="CDB Nubank", type_name="Renda Fixa", initial_amount=Decimal("10000"),
                    current_amount=Decimal("10800"), institution="Nubank", start_date=date(2025, 6, 1)),
            ],
        ]

        from src.agents.finance.tools import get_investment_portfolio

        result = await get_investment_portfolio.ainvoke({})

        assert "CDB Nubank" in result
        assert "10,800" in result
        assert "Renda Fixa" in result

    async def test_returns_empty(self, patch_pools):
        finai = patch_pools["finai"]
        finai.fetch.side_effect = [
            Exception("relation does not exist"),  # view
            [],  # direct query
        ]

        from src.agents.finance.tools import get_investment_portfolio

        result = await get_investment_portfolio.ainvoke({})

        assert "Nenhum" in result


# ---------------------------------------------------------------------------
# get_subscriptions_summary (finAI read)
# ---------------------------------------------------------------------------

class TestGetSubscriptionsSummary:
    async def test_returns_subscriptions(self, patch_pools):
        finai = patch_pools["finai"]
        finai.fetch.return_value = [
            row(name="Claude Max", expected_amount=Decimal("200"), frequency="monthly"),
            row(name="Spotify", expected_amount=Decimal("35"), frequency="monthly"),
        ]

        from src.agents.finance.tools import get_subscriptions_summary

        result = await get_subscriptions_summary.ainvoke({})

        assert "Claude Max" in result
        assert "Spotify" in result
        assert "235" in result  # total monthly

    async def test_returns_empty(self, patch_pools):
        finai = patch_pools["finai"]
        finai.fetch.return_value = []

        from src.agents.finance.tools import get_subscriptions_summary

        result = await get_subscriptions_summary.ainvoke({})

        assert "Nenhuma" in result


# ---------------------------------------------------------------------------
# get_spending_trend (finAI read)
# ---------------------------------------------------------------------------

class TestGetSpendingTrend:
    async def test_returns_trend(self, patch_pools):
        finai = patch_pools["finai"]
        finai.fetch.return_value = [
            row(month="2025-09", total=Decimal("6500"), cnt=20),
            row(month="2025-10", total=Decimal("7200"), cnt=22),
            row(month="2025-11", total=Decimal("6800"), cnt=18),
            row(month="2025-12", total=Decimal("8500"), cnt=25),
            row(month="2026-01", total=Decimal("7100"), cnt=21),
            row(month="2026-02", total=Decimal("7800"), cnt=23),
        ]

        from src.agents.finance.tools import get_spending_trend

        result = await get_spending_trend.ainvoke({"months": 6})

        assert "Tendência" in result
        assert "2025-09" in result
        assert "2026-02" in result
        assert "Média" in result.lower() or "média" in result

    async def test_rejects_invalid_months(self, patch_pools):
        from src.agents.finance.tools import get_spending_trend

        result = await get_spending_trend.ainvoke({"months": 0})

        assert "entre 1 e 24" in result


# ---------------------------------------------------------------------------
# create_financial_goal (Life OS write)
# ---------------------------------------------------------------------------

class TestCreateFinancialGoal:
    async def test_creates_goal_with_monthly_needed(self, patch_pools):
        life_os = patch_pools["life_os"]
        life_os.fetchrow.return_value = row(
            id=FAKE_GOAL_ID,
            title="Reserva de emergência",
            target_amount=Decimal("36000"),
            current_amount=Decimal("12000"),
            target_date=date(2027, 1, 1),
        )

        from src.agents.finance.tools import create_financial_goal

        result = await create_financial_goal.ainvoke({
            "title": "Reserva de emergência",
            "target_amount": 36000.0,
            "current_amount": 12000.0,
            "target_date": "2027-01-01",
        })

        assert FAKE_GOAL_ID in result
        assert "Reserva" in result
        assert "36,000" in result
        assert "Aporte mensal" in result

    async def test_rejects_zero_target(self, patch_pools):
        from src.agents.finance.tools import create_financial_goal

        result = await create_financial_goal.ainvoke({
            "title": "Meta X",
            "target_amount": 0,
        })

        assert "maior que 0" in result.lower()
        patch_pools["life_os"].fetchrow.assert_not_called()


# ---------------------------------------------------------------------------
# get_net_worth (combined finAI + Life OS)
# ---------------------------------------------------------------------------

class TestGetNetWorth:
    async def test_calculates_net_worth(self, patch_pools):
        finai = patch_pools["finai"]
        life_os = patch_pools["life_os"]

        # finAI investments
        finai.fetchrow.return_value = row(total=Decimal("150000"))

        # Life OS accounts + snapshots
        life_os.fetchrow.side_effect = [
            row(assets=Decimal("50000"), liabilities=Decimal("2000")),
        ]
        life_os.fetch.return_value = [
            row(snapshot_date=date(2026, 1, 31), net_worth=Decimal("190000")),
        ]

        from src.agents.finance.tools import get_net_worth

        result = await get_net_worth.ainvoke({})

        assert "200,000" in result   # total assets (50k + 150k)
        assert "50,000" in result    # bank
        assert "150,000" in result   # investments
        assert "198,000" in result   # net worth (200k - 2k)


# ---------------------------------------------------------------------------
# snapshot_net_worth (Life OS write)
# ---------------------------------------------------------------------------

class TestSnapshotNetWorth:
    async def test_creates_snapshot(self, patch_pools):
        life_os = patch_pools["life_os"]
        life_os.fetchrow.return_value = row(
            id=FAKE_SNAPSHOT_ID,
            snapshot_date=date(2026, 2, 22),
            is_new=True,
        )

        from src.agents.finance.tools import snapshot_net_worth

        result = await snapshot_net_worth.ainvoke({
            "total_assets": 200000.0,
            "total_liabilities": 2000.0,
        })

        assert FAKE_SNAPSHOT_ID in result
        assert "criado" in result
        assert "198,000" in result


# ---------------------------------------------------------------------------
# suggest_budget_adjustment (finAI read)
# ---------------------------------------------------------------------------

class TestSuggestBudgetAdjustment:
    async def test_analyzes_budget(self, patch_pools):
        finai = patch_pools["finai"]
        finai.fetchrow.return_value = row(
            avg_income=Decimal("12000"),
            avg_expense=Decimal("9000"),
        )
        finai.fetch.return_value = [
            row(name="Moradia", avg_monthly=Decimal("2500"), cnt=3),
            row(name="Alimentação", avg_monthly=Decimal("1500"), cnt=30),
        ]

        from src.agents.finance.tools import suggest_budget_adjustment

        result = await suggest_budget_adjustment.ainvoke({"target_savings": 5000.0})

        assert "12,000" in result
        assert "9,000" in result
        assert "Moradia" in result


# ---------------------------------------------------------------------------
# analyze_investment_allocation (finAI read)
# ---------------------------------------------------------------------------

class TestAnalyzeInvestmentAllocation:
    async def test_compares_with_profile(self, patch_pools):
        finai = patch_pools["finai"]
        finai.fetch.return_value = [
            row(name="CDB Nubank", type_name="fixed_income", current_amount=Decimal("50000")),
            row(name="IVVB11", type_name="etf", current_amount=Decimal("30000")),
            row(name="MXRF11", type_name="fii", current_amount=Decimal("2000")),
        ]

        from src.agents.finance.tools import analyze_investment_allocation

        result = await analyze_investment_allocation.ainvoke({"target_profile": "aggressive"})

        assert "aggressive" in result
        assert "fixed_income" in result
        assert "etf" in result

    async def test_returns_message_when_empty(self, patch_pools):
        finai = patch_pools["finai"]
        finai.fetch.return_value = []

        from src.agents.finance.tools import analyze_investment_allocation

        result = await analyze_investment_allocation.ainvoke({})

        assert "Nenhum" in result
