"""Unit tests for Finance agent tools — mocked database."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

FAKE_TX_ID = str(uuid.uuid4())
FAKE_ACCOUNT_ID = str(uuid.uuid4())
FAKE_CATEGORY_ID = str(uuid.uuid4())
FAKE_GOAL_ID = str(uuid.uuid4())
FAKE_HOLDING_ID = str(uuid.uuid4())
FAKE_SNAPSHOT_ID = str(uuid.uuid4())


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
    pool = MagicMock()
    pool.fetchrow = AsyncMock()
    pool.fetch = AsyncMock()
    pool.execute = AsyncMock()
    pool.fetchval = AsyncMock()
    return pool


@pytest.fixture(autouse=True)
def patch_pool(mock_pool):
    with patch("src.agents.finance.tools.get_pool", return_value=mock_pool):
        yield mock_pool


# ---------------------------------------------------------------------------
# log_transaction
# ---------------------------------------------------------------------------

class TestLogTransaction:
    async def test_inserts_and_updates_balance(self, patch_pool):
        patch_pool.fetchrow.side_effect = [
            row(id=FAKE_ACCOUNT_ID, name="Nubank Corrente"),   # _resolve_account
            row(id=FAKE_CATEGORY_ID, name="Moradia"),          # _resolve_category
            row(id=FAKE_TX_ID, date=date(2026, 2, 22)),        # INSERT transaction
            row(current_balance=Decimal("7500.00")),            # UPDATE balance
        ]

        from src.agents.finance.tools import log_transaction

        result = await log_transaction.ainvoke({
            "amount": 2500.0,
            "transaction_type": "expense",
            "description": "Aluguel março",
            "account_name": "Nubank Corrente",
            "category_name": "Moradia",
        })

        assert FAKE_TX_ID in result
        assert "Aluguel março" in result
        assert "Moradia" in result
        assert "7,500.00" in result  # new balance
        # Verify balance update was called with negative delta for expense
        balance_call = patch_pool.fetchrow.call_args_list[3]
        assert balance_call.args[1] == -2500.0  # expense → negative

    async def test_income_adds_to_balance(self, patch_pool):
        patch_pool.fetchrow.side_effect = [
            row(id=FAKE_ACCOUNT_ID, name="Nubank Corrente"),
            row(id=FAKE_TX_ID, date=date(2026, 2, 22)),
            row(current_balance=Decimal("22000.00")),
        ]

        from src.agents.finance.tools import log_transaction

        result = await log_transaction.ainvoke({
            "amount": 12000.0,
            "transaction_type": "income",
            "description": "Salário fevereiro",
            "account_name": "Nubank Corrente",
        })

        assert FAKE_TX_ID in result
        # Verify balance update was called with positive delta for income
        balance_call = patch_pool.fetchrow.call_args_list[2]
        assert balance_call.args[1] == 12000.0  # income → positive

    async def test_rejects_zero_amount(self, patch_pool):
        from src.agents.finance.tools import log_transaction

        result = await log_transaction.ainvoke({
            "amount": 0,
            "transaction_type": "expense",
            "description": "Test",
            "account_name": "X",
        })

        assert "maior que 0" in result.lower()
        patch_pool.fetchrow.assert_not_called()

    async def test_rejects_negative_amount(self, patch_pool):
        from src.agents.finance.tools import log_transaction

        result = await log_transaction.ainvoke({
            "amount": -50.0,
            "transaction_type": "expense",
            "description": "Test",
            "account_name": "X",
        })

        assert "maior que 0" in result.lower()

    async def test_rejects_invalid_transaction_type(self, patch_pool):
        from src.agents.finance.tools import log_transaction

        result = await log_transaction.ainvoke({
            "amount": 100.0,
            "transaction_type": "refund",
            "description": "Test",
            "account_name": "X",
        })

        assert "inválido" in result.lower() or "invalid" in result.lower()

    async def test_returns_error_when_account_not_found(self, patch_pool):
        patch_pool.fetchrow.return_value = None  # _resolve_account fails

        from src.agents.finance.tools import log_transaction

        result = await log_transaction.ainvoke({
            "amount": 100.0,
            "transaction_type": "expense",
            "description": "Test",
            "account_name": "Conta Inexistente",
        })

        assert "não encontrada" in result.lower()

    async def test_returns_error_when_category_not_found(self, patch_pool):
        patch_pool.fetchrow.side_effect = [
            row(id=FAKE_ACCOUNT_ID, name="Nubank"),  # account found
            None,                                      # category not found
        ]

        from src.agents.finance.tools import log_transaction

        result = await log_transaction.ainvoke({
            "amount": 100.0,
            "transaction_type": "expense",
            "description": "Test",
            "account_name": "Nubank",
            "category_name": "Inexistente",
        })

        assert "não encontrada" in result.lower()


# ---------------------------------------------------------------------------
# get_monthly_summary
# ---------------------------------------------------------------------------

class TestGetMonthlySummary:
    async def test_returns_summary(self, patch_pool):
        patch_pool.fetch.side_effect = [
            [  # current month by type
                row(transaction_type="income", cnt=2, total=Decimal("12000")),
                row(transaction_type="expense", cnt=15, total=Decimal("7800")),
            ],
            [  # top categories
                row(name="Moradia", total=Decimal("2500")),
                row(name="Alimentação", total=Decimal("1200")),
            ],
            [  # previous month
                row(transaction_type="income", total=Decimal("12000")),
                row(transaction_type="expense", total=Decimal("7480")),
            ],
        ]

        from src.agents.finance.tools import get_monthly_summary

        result = await get_monthly_summary.ainvoke({"month": "2026-02"})

        assert "12,000.00" in result
        assert "7,800.00" in result
        assert "Moradia" in result
        assert "2026-02" in result

    async def test_rejects_invalid_format(self, patch_pool):
        from src.agents.finance.tools import get_monthly_summary

        result = await get_monthly_summary.ainvoke({"month": "02-2026"})

        assert "inválido" in result.lower() or "Formato" in result


# ---------------------------------------------------------------------------
# get_category_spending
# ---------------------------------------------------------------------------

class TestGetCategorySpending:
    async def test_returns_spending_with_budget(self, patch_pool):
        patch_pool.fetchrow.side_effect = [
            row(id=FAKE_CATEGORY_ID, name="Alimentação"),  # _resolve_category
            row(monthly_limit=Decimal("1200")),             # budget limit
            row(total=Decimal("1420"), cnt=12),              # total spent
            row(total=Decimal("1100")),                      # previous period
        ]
        patch_pool.fetch.return_value = [
            row(date=date(2026, 2, 3), description="Supermercado", amount=Decimal("380")),
        ]

        from src.agents.finance.tools import get_category_spending

        result = await get_category_spending.ainvoke({"category_name": "Alimentação"})

        assert "Alimentação" in result
        assert "1,420" in result
        assert "ACIMA" in result  # over budget
        assert "1,200" in result  # limit

    async def test_returns_error_for_unknown_category(self, patch_pool):
        patch_pool.fetchrow.return_value = None

        from src.agents.finance.tools import get_category_spending

        result = await get_category_spending.ainvoke({"category_name": "Inexistente"})

        assert "não encontrada" in result.lower()


# ---------------------------------------------------------------------------
# create_financial_goal
# ---------------------------------------------------------------------------

class TestCreateFinancialGoal:
    async def test_creates_goal_with_monthly_needed(self, patch_pool):
        patch_pool.fetchrow.return_value = row(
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

    async def test_rejects_zero_target(self, patch_pool):
        from src.agents.finance.tools import create_financial_goal

        result = await create_financial_goal.ainvoke({
            "title": "Meta X",
            "target_amount": 0,
        })

        assert "maior que 0" in result.lower()
        patch_pool.fetchrow.assert_not_called()

    async def test_rejects_negative_target(self, patch_pool):
        from src.agents.finance.tools import create_financial_goal

        result = await create_financial_goal.ainvoke({
            "title": "Meta X",
            "target_amount": -1000,
        })

        assert "maior que 0" in result.lower()


# ---------------------------------------------------------------------------
# update_holding
# ---------------------------------------------------------------------------

class TestUpdateHolding:
    async def test_creates_new_holding(self, patch_pool):
        patch_pool.fetchrow.side_effect = [
            row(id=FAKE_ACCOUNT_ID, name="Clear Corretora"),  # _resolve_account
            None,                                              # existing lookup → not found
            row(                                               # INSERT RETURNING
                id=FAKE_HOLDING_ID,
                name="iShares S&P 500",
                ticker="IVVB11",
                asset_type="etf",
                quantity=Decimal("150"),
                average_cost=Decimal("312.50"),
                current_price=Decimal("338.00"),
            ),
        ]

        from src.agents.finance.tools import update_holding

        result = await update_holding.ainvoke({
            "name": "iShares S&P 500",
            "asset_type": "etf",
            "account_name": "Clear Corretora",
            "quantity": 150.0,
            "average_cost": 312.50,
            "ticker": "IVVB11",
            "current_price": 338.0,
        })

        assert FAKE_HOLDING_ID in result
        assert "criada" in result  # new position
        assert "IVVB11" in result

    async def test_updates_existing_holding(self, patch_pool):
        existing_id = str(uuid.uuid4())
        patch_pool.fetchrow.side_effect = [
            row(id=FAKE_ACCOUNT_ID, name="Clear Corretora"),
            row(id=existing_id),                              # existing found
            row(                                               # UPDATE RETURNING
                id=existing_id,
                name="Petrobras PN",
                ticker="PETR4",
                asset_type="stock",
                quantity=Decimal("200"),
                average_cost=Decimal("30.00"),
                current_price=Decimal("35.00"),
            ),
        ]

        from src.agents.finance.tools import update_holding

        result = await update_holding.ainvoke({
            "name": "Petrobras PN",
            "asset_type": "stock",
            "account_name": "Clear Corretora",
            "quantity": 200.0,
            "average_cost": 30.0,
            "ticker": "PETR4",
            "current_price": 35.0,
        })

        assert "atualizada" in result
        assert "PETR4" in result

    async def test_rejects_negative_quantity(self, patch_pool):
        from src.agents.finance.tools import update_holding

        result = await update_holding.ainvoke({
            "name": "X",
            "asset_type": "stock",
            "account_name": "Y",
            "quantity": -10,
            "average_cost": 30,
        })

        assert ">= 0" in result

    async def test_rejects_negative_average_cost(self, patch_pool):
        from src.agents.finance.tools import update_holding

        result = await update_holding.ainvoke({
            "name": "X",
            "asset_type": "stock",
            "account_name": "Y",
            "quantity": 10,
            "average_cost": -5,
        })

        assert ">= 0" in result

    async def test_rejects_invalid_asset_type(self, patch_pool):
        from src.agents.finance.tools import update_holding

        result = await update_holding.ainvoke({
            "name": "X",
            "asset_type": "forex",
            "account_name": "Y",
            "quantity": 10,
            "average_cost": 30,
        })

        assert "inválido" in result.lower()

    async def test_returns_error_when_account_not_found(self, patch_pool):
        patch_pool.fetchrow.return_value = None

        from src.agents.finance.tools import update_holding

        result = await update_holding.ainvoke({
            "name": "X",
            "asset_type": "stock",
            "account_name": "Inexistente",
            "quantity": 10,
            "average_cost": 30,
        })

        assert "não encontrada" in result.lower()


# ---------------------------------------------------------------------------
# get_portfolio_summary
# ---------------------------------------------------------------------------

class TestGetPortfolioSummary:
    async def test_calculates_allocation(self, patch_pool):
        patch_pool.fetch.return_value = [
            row(name="PETR4", ticker="PETR4", asset_type="stock",
                quantity=Decimal("1000"), average_cost=Decimal("30"), current_price=Decimal("35")),
            row(name="IVVB11", ticker="IVVB11", asset_type="etf",
                quantity=Decimal("100"), average_cost=Decimal("300"), current_price=Decimal("350")),
        ]

        from src.agents.finance.tools import get_portfolio_summary

        result = await get_portfolio_summary.ainvoke({})

        # PETR4 value: 1000*35 = 35000, IVVB11: 100*350 = 35000, total = 70000
        assert "70,000" in result
        # Each is 50% of portfolio → PETR4 should trigger concentration alert (>20%)
        assert "50%" in result
        assert "concentração" in result.lower() or "Alertas" in result

    async def test_returns_message_when_empty(self, patch_pool):
        patch_pool.fetch.return_value = []

        from src.agents.finance.tools import get_portfolio_summary

        result = await get_portfolio_summary.ainvoke({})

        assert "Nenhum" in result


# ---------------------------------------------------------------------------
# get_net_worth
# ---------------------------------------------------------------------------

class TestGetNetWorth:
    async def test_calculates_net_worth(self, patch_pool):
        patch_pool.fetchrow.side_effect = [
            row(assets=Decimal("50000"), liabilities=Decimal("2000")),  # accounts
            row(total=Decimal("150000")),                                # investments
        ]
        patch_pool.fetch.return_value = [
            row(snapshot_date=date(2026, 1, 31), net_worth=Decimal("190000")),
        ]

        from src.agents.finance.tools import get_net_worth

        result = await get_net_worth.ainvoke({})

        # Assets: 50k + 150k = 200k. Liabilities: 2k. Net: 198k
        assert "200,000" in result   # total assets
        assert "50,000" in result    # bank
        assert "150,000" in result   # investments
        assert "2,000" in result     # liabilities
        assert "198,000" in result   # net worth
        assert "190,000" in result   # historical snapshot


# ---------------------------------------------------------------------------
# snapshot_net_worth
# ---------------------------------------------------------------------------

class TestSnapshotNetWorth:
    async def test_creates_snapshot(self, patch_pool):
        patch_pool.fetchrow.return_value = row(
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
        assert "198,000" in result  # net_worth = 200k - 2k

    async def test_updates_existing_snapshot(self, patch_pool):
        patch_pool.fetchrow.return_value = row(
            id=FAKE_SNAPSHOT_ID,
            snapshot_date=date(2026, 2, 22),
            is_new=False,
        )

        from src.agents.finance.tools import snapshot_net_worth

        result = await snapshot_net_worth.ainvoke({
            "total_assets": 210000.0,
            "total_liabilities": 3000.0,
        })

        assert "atualizado" in result


# ---------------------------------------------------------------------------
# suggest_budget_adjustment
# ---------------------------------------------------------------------------

class TestSuggestBudgetAdjustment:
    async def test_identifies_over_budget_categories(self, patch_pool):
        patch_pool.fetchrow.return_value = row(
            avg_income=Decimal("12000"),
            avg_expense=Decimal("9000"),
        )
        patch_pool.fetch.return_value = [
            row(name="Alimentação", monthly_limit=Decimal("1200"), avg_monthly=Decimal("1500")),
            row(name="Lazer", monthly_limit=Decimal("500"), avg_monthly=Decimal("400")),
        ]

        from src.agents.finance.tools import suggest_budget_adjustment

        result = await suggest_budget_adjustment.ainvoke({"target_savings": 5000.0})

        assert "12,000" in result   # income
        assert "9,000" in result    # expense
        assert "Alimentação" in result
        assert "acima" in result.lower()
        # Lazer is under limit, should NOT appear in suggestions
        assert "Lazer" not in result


# ---------------------------------------------------------------------------
# analyze_investment_allocation
# ---------------------------------------------------------------------------

class TestAnalyzeInvestmentAllocation:
    async def test_compares_with_profile(self, patch_pool):
        patch_pool.fetch.return_value = [
            row(name="CDB Nubank", ticker=None, asset_type="fixed_income",
                quantity=Decimal("1"), average_cost=Decimal("50000"), current_price=Decimal("50000")),
            row(name="IVVB11", ticker="IVVB11", asset_type="etf",
                quantity=Decimal("100"), average_cost=Decimal("300"), current_price=Decimal("300")),
            row(name="MXRF11", ticker="MXRF11", asset_type="fii",
                quantity=Decimal("200"), average_cost=Decimal("10"), current_price=Decimal("10")),
        ]

        from src.agents.finance.tools import analyze_investment_allocation

        # Total: 50k + 30k + 2k = 82k
        # fixed_income: 61%, etf: 37%, fii: 2%
        result = await analyze_investment_allocation.ainvoke({"target_profile": "aggressive"})

        assert "aggressive" in result
        assert "fixed_income" in result
        assert "etf" in result
        assert "Desvios" in result or "desvios" in result

    async def test_returns_message_when_empty(self, patch_pool):
        patch_pool.fetch.return_value = []

        from src.agents.finance.tools import analyze_investment_allocation

        result = await analyze_investment_allocation.ainvoke({})

        assert "Nenhum" in result
