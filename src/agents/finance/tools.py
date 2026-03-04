"""Finance agent tools — transactions, budget, investments, net worth."""
from __future__ import annotations

import json
import logging
from datetime import date, datetime
from decimal import Decimal

from langchain_core.tools import tool

from src.shared.database import get_pool
from src.shared.tools import parse_date, safe_tool_call

logger = logging.getLogger(__name__)

DEFAULT_USER_ID = "00000000-0000-0000-0000-000000000001"

VALID_TRANSACTION_TYPES = ("income", "expense", "transfer", "investment")
VALID_ASSET_TYPES = ("stock", "etf", "fii", "crypto", "fixed_income", "other")
TARGET_PROFILES: dict[str, dict[str, int]] = {
    "conservative": {"fixed_income": 50, "fii": 20, "etf": 15, "stock": 10, "crypto": 0, "other": 5},
    "moderate": {"fixed_income": 30, "fii": 20, "etf": 25, "stock": 20, "crypto": 5, "other": 0},
    "aggressive": {"fixed_income": 10, "fii": 15, "etf": 30, "stock": 30, "crypto": 10, "other": 5},
}


def _dec(v: Decimal | None) -> float | None:
    """Convert Decimal to float for display, preserving None."""
    return float(v) if v is not None else None


async def _resolve_account(pool, name: str) -> tuple[str, str] | None:
    """Find financial account by name (ILIKE). Returns (id, name) or None."""
    row = await pool.fetchrow(
        "SELECT id, name FROM financial_accounts WHERE user_id = $1 AND name ILIKE $2 AND is_active = TRUE",
        DEFAULT_USER_ID,
        name,
    )
    if row:
        return str(row["id"]), row["name"]
    return None


async def _resolve_category(pool, name: str) -> tuple[str, str] | None:
    """Find budget category by name (ILIKE). Returns (id, name) or None."""
    row = await pool.fetchrow(
        "SELECT id, name FROM budget_categories WHERE user_id = $1 AND name ILIKE $2 AND is_active = TRUE",
        DEFAULT_USER_ID,
        name,
    )
    if row:
        return str(row["id"]), row["name"]
    return None


# =============================================================================
# Transactions
# =============================================================================

@tool
@safe_tool_call
async def log_transaction(
    amount: float,
    transaction_type: str,
    description: str,
    account_name: str,
    category_name: str | None = None,
    date: str | None = None,
    is_recurring: bool = False,
) -> str:
    """Record a financial transaction. Use interrupt() before confirming transactions
    with amount above R$ 1,000. For smaller amounts, record directly.

    Args:
        amount: Absolute value in BRL. Always positive — the type defines the sign.
        transaction_type: income, expense, transfer or investment.
        description: Clear description. E.g. 'Aluguel março', 'Salário fevereiro'.
        account_name: Account name to debit/credit. E.g. 'Nubank Corrente'.
        category_name: Budget category name. E.g. 'Moradia', 'Alimentação'. Optional.
        date: Date in YYYY-MM-DD format. Defaults to today.
        is_recurring: True for fixed monthly expenses (rent, subscriptions).
    """
    if amount <= 0:
        return "Erro: amount deve ser maior que 0."
    if transaction_type not in VALID_TRANSACTION_TYPES:
        return f"Tipo inválido: '{transaction_type}'. Use: {', '.join(VALID_TRANSACTION_TYPES)}"

    pool = get_pool()

    acct = await _resolve_account(pool, account_name)
    if not acct:
        return f"Conta não encontrada: '{account_name}'. Verifique o nome e tente novamente."
    account_id, canonical_account = acct

    category_id = None
    canonical_category = None
    if category_name:
        cat = await _resolve_category(pool, category_name)
        if not cat:
            return f"Categoria não encontrada: '{category_name}'. Verifique o nome e tente novamente."
        category_id, canonical_category = cat

    tx_date = parse_date(date) if date else datetime.now().date()

    row = await pool.fetchrow(
        """
        INSERT INTO transactions
            (user_id, account_id, category_id, amount, transaction_type,
             description, date, is_recurring)
        VALUES ($1, $2, $3, $4, $5, $6, $7::date, $8)
        RETURNING id, date
        """,
        DEFAULT_USER_ID,
        account_id,
        category_id,
        amount,
        transaction_type,
        description,
        tx_date,
        is_recurring,
    )

    # Update account balance
    balance_delta = amount if transaction_type == "income" else -amount
    balance_row = await pool.fetchrow(
        """
        UPDATE financial_accounts
        SET current_balance = current_balance + $1
        WHERE id = $2
        RETURNING current_balance
        """,
        balance_delta,
        account_id,
    )

    new_balance = _dec(balance_row["current_balance"]) if balance_row else None

    parts = [
        f"Transação registrada (ID: {row['id']})",
        f"  {description}: R$ {amount:,.2f} ({transaction_type})",
        f"  Conta: {canonical_account}",
    ]
    if canonical_category:
        parts.append(f"  Categoria: {canonical_category}")
    parts.append(f"  Data: {row['date']}")
    if new_balance is not None:
        parts.append(f"  Novo saldo da conta: R$ {new_balance:,.2f}")
    return "\n".join(parts)


# =============================================================================
# Monthly Analysis
# =============================================================================

@tool
@safe_tool_call
async def get_monthly_summary(month: str | None = None) -> str:
    """Return the financial summary for a month: income, expenses, investments and
    net savings. Compares with the previous month to identify trends.

    Args:
        month: Month in YYYY-MM format. Defaults to current month.
    """
    if month is None:
        month = datetime.now().strftime("%Y-%m")

    if len(month) != 7 or month[4] != "-":
        return f"Formato inválido: '{month}'. Use YYYY-MM."

    pool = get_pool()

    # Current month totals by type
    rows = await pool.fetch(
        """
        SELECT transaction_type, COUNT(*) AS cnt, COALESCE(SUM(amount), 0) AS total
        FROM transactions
        WHERE user_id = $1
          AND TO_CHAR(date, 'YYYY-MM') = $2
        GROUP BY transaction_type
        """,
        DEFAULT_USER_ID,
        month,
    )

    totals: dict[str, dict] = {}
    for r in rows:
        totals[r["transaction_type"]] = {"total": _dec(r["total"]), "count": r["cnt"]}

    income = totals.get("income", {"total": 0.0, "count": 0})
    expenses = totals.get("expense", {"total": 0.0, "count": 0})
    investments = totals.get("investment", {"total": 0.0, "count": 0})

    saved = income["total"] - expenses["total"] - investments["total"]
    savings_rate = (saved / income["total"] * 100) if income["total"] > 0 else 0

    # Top expense categories
    cat_rows = await pool.fetch(
        """
        SELECT bc.name, COALESCE(SUM(t.amount), 0) AS total
        FROM transactions t
        JOIN budget_categories bc ON t.category_id = bc.id
        WHERE t.user_id = $1
          AND TO_CHAR(t.date, 'YYYY-MM') = $2
          AND t.transaction_type = 'expense'
        GROUP BY bc.name
        ORDER BY total DESC
        LIMIT 5
        """,
        DEFAULT_USER_ID,
        month,
    )

    # Previous month for comparison
    year, mon = int(month[:4]), int(month[5:7])
    if mon == 1:
        prev_month = f"{year - 1}-12"
    else:
        prev_month = f"{year}-{mon - 1:02d}"

    prev_rows = await pool.fetch(
        """
        SELECT transaction_type, COALESCE(SUM(amount), 0) AS total
        FROM transactions
        WHERE user_id = $1
          AND TO_CHAR(date, 'YYYY-MM') = $2
        GROUP BY transaction_type
        """,
        DEFAULT_USER_ID,
        prev_month,
    )

    prev_totals: dict[str, float] = {}
    for r in prev_rows:
        prev_totals[r["transaction_type"]] = _dec(r["total"])

    prev_expenses = prev_totals.get("expense", 0.0)
    prev_income = prev_totals.get("income", 0.0)
    prev_saved = prev_income - prev_expenses - prev_totals.get("investment", 0.0)
    prev_savings_rate = (prev_saved / prev_income * 100) if prev_income > 0 else 0

    lines = [
        f"Resumo financeiro — {month}\n",
        f"Receitas: R$ {income['total']:,.2f} ({income['count']} transações)",
        f"Despesas: R$ {expenses['total']:,.2f} ({expenses['count']} transações)",
        f"Investimentos: R$ {investments['total']:,.2f}",
        f"Saldo líquido: R$ {saved:,.2f}",
        f"Taxa de poupança: {savings_rate:.0f}%",
    ]

    if cat_rows:
        lines.append("\nTop categorias de despesa:")
        for c in cat_rows:
            pct = (_dec(c["total"]) / expenses["total"] * 100) if expenses["total"] > 0 else 0
            lines.append(f"  • {c['name']}: R$ {_dec(c['total']):,.2f} ({pct:.0f}%)")

    if prev_expenses > 0 or prev_income > 0:
        exp_delta = expenses["total"] - prev_expenses
        sr_delta = savings_rate - prev_savings_rate
        sign_e = "+" if exp_delta > 0 else ""
        sign_s = "+" if sr_delta > 0 else ""
        lines.append(
            f"\nvs {prev_month}: despesas {sign_e}R$ {exp_delta:,.2f} | "
            f"taxa de poupança {sign_s}{sr_delta:.0f}pp"
        )

    return "\n".join(lines)


@tool
@safe_tool_call
async def get_category_spending(
    category_name: str | None = None,
    months: int = 1,
) -> str:
    """Return detailed spending by category for a period, with comparison to budget
    and previous period. Use when the user asks about a specific category or wants
    to understand where their money went.

    Args:
        category_name: Category name. NULL = all categories.
        months: Look-back window in months. Defaults to 1.
    """
    pool = get_pool()

    # Current period
    conditions = [
        "t.user_id = $1",
        "t.transaction_type = 'expense'",
        "t.date >= CURRENT_DATE - ($2 || ' months')::interval",
    ]
    params: list = [DEFAULT_USER_ID, str(months)]

    category_id = None
    canonical_category = None
    monthly_limit = None

    if category_name:
        cat = await _resolve_category(pool, category_name)
        if not cat:
            return f"Categoria não encontrada: '{category_name}'."
        category_id, canonical_category = cat
        conditions.append(f"t.category_id = ${len(params) + 1}")
        params.append(category_id)

        limit_row = await pool.fetchrow(
            "SELECT monthly_limit FROM budget_categories WHERE id = $1",
            category_id,
        )
        if limit_row and limit_row["monthly_limit"]:
            monthly_limit = _dec(limit_row["monthly_limit"])

    # Total spent
    total_row = await pool.fetchrow(
        f"""
        SELECT COALESCE(SUM(t.amount), 0) AS total, COUNT(*) AS cnt
        FROM transactions t
        WHERE {' AND '.join(conditions)}
        """,
        *params,
    )
    total_spent = _dec(total_row["total"])

    # Transactions list
    tx_rows = await pool.fetch(
        f"""
        SELECT t.date, t.description, t.amount
        FROM transactions t
        WHERE {' AND '.join(conditions)}
        ORDER BY t.amount DESC
        LIMIT 10
        """,
        *params,
    )

    # Previous period for comparison
    prev_row = await pool.fetchrow(
        f"""
        SELECT COALESCE(SUM(t.amount), 0) AS total
        FROM transactions t
        WHERE t.user_id = $1
          AND t.transaction_type = 'expense'
          AND t.date >= CURRENT_DATE - ($2 || ' months')::interval
          AND t.date < CURRENT_DATE - ($3 || ' months')::interval
          {f'AND t.category_id = ${4}' if category_id else ''}
        """,
        DEFAULT_USER_ID,
        str(months * 2),
        str(months),
        *([category_id] if category_id else []),
    )
    prev_total = _dec(prev_row["total"]) if prev_row else 0.0

    title = canonical_category or "Todas as categorias"
    lines = [f"Gastos: {title} ({months} {'mês' if months == 1 else 'meses'})\n"]
    lines.append(f"Total: R$ {total_spent:,.2f} ({total_row['cnt']} transações)")

    if monthly_limit:
        over = total_spent - (monthly_limit * months)
        if over > 0:
            pct = (over / (monthly_limit * months)) * 100
            lines.append(f"Limite mensal: R$ {monthly_limit:,.2f} — ACIMA em R$ {over:,.2f} ({pct:.0f}%)")
        else:
            lines.append(f"Limite mensal: R$ {monthly_limit:,.2f} — dentro do orçamento")

    if tx_rows:
        lines.append("\nMaiores transações:")
        for t in tx_rows[:5]:
            lines.append(f"  • {t['date']} — {t['description']}: R$ {_dec(t['amount']):,.2f}")

    if prev_total > 0:
        delta = total_spent - prev_total
        pct = (delta / prev_total * 100) if prev_total > 0 else 0
        sign = "+" if delta > 0 else ""
        lines.append(f"\nvs período anterior: {sign}R$ {delta:,.2f} ({sign}{pct:.0f}%)")

    return "\n".join(lines)


# =============================================================================
# Financial Goals
# =============================================================================

@tool
@safe_tool_call
async def create_financial_goal(
    title: str,
    target_amount: float,
    target_date: str | None = None,
    current_amount: float = 0.0,
    priority: int = 1,
    strategy: str | None = None,
) -> str:
    """Create a financial goal with a target amount and deadline. Automatically
    calculates the monthly contribution needed. Use interrupt() to confirm before saving.

    Args:
        title: Goal name. E.g. 'Reserva de emergência', 'Entrada do apartamento'.
        target_amount: Target value in BRL. Must be > 0.
        target_date: Target date in YYYY-MM-DD format. NULL = open-ended goal.
        current_amount: Amount already accumulated. Defaults to 0.
        priority: Priority from 1 (low) to 5 (critical). Defaults to 1.
        strategy: Execution strategy description.
    """
    if target_amount <= 0:
        return "Erro: target_amount deve ser maior que 0."

    pool = get_pool()

    row = await pool.fetchrow(
        """
        INSERT INTO financial_goals
            (user_id, title, target_amount, current_amount, target_date, priority, strategy)
        VALUES ($1, $2, $3, $4, $5::date, $6, $7)
        RETURNING id, title, target_amount, current_amount, target_date
        """,
        DEFAULT_USER_ID,
        title,
        target_amount,
        current_amount,
        parse_date(target_date),
        priority,
        strategy,
    )

    remaining = target_amount - current_amount
    progress = (current_amount / target_amount * 100) if target_amount > 0 else 0

    # Calculate monthly contribution needed
    monthly_needed = None
    if target_date:
        td = row["target_date"]
        today = datetime.now().date()
        months_left = (td.year - today.year) * 12 + (td.month - today.month)
        if months_left > 0:
            monthly_needed = remaining / months_left

    lines = [
        f"Meta financeira criada (ID: {row['id']})",
        f"  Título: {row['title']}",
        f"  Valor-alvo: R$ {target_amount:,.2f}",
        f"  Atual: R$ {current_amount:,.2f} ({progress:.0f}%)",
        f"  Faltam: R$ {remaining:,.2f}",
    ]
    if target_date:
        lines.append(f"  Prazo: {row['target_date']}")
    if monthly_needed is not None:
        lines.append(f"  Aporte mensal necessário: R$ {monthly_needed:,.2f}")

    return "\n".join(lines)


# =============================================================================
# Investments
# =============================================================================

@tool
@safe_tool_call
async def update_holding(
    name: str,
    asset_type: str,
    account_name: str,
    quantity: float,
    average_cost: float,
    ticker: str | None = None,
    current_price: float | None = None,
) -> str:
    """Update or create an investment holding. Use to record new contributions,
    partial sales or update the current price of an asset. Never estimate prices.

    Args:
        name: Asset name. E.g. 'Petrobras PN', 'iShares S&P 500', 'CDB Nubank'.
        asset_type: stock, etf, fii, crypto, fixed_income or other.
        account_name: Custodian account name. E.g. 'Clear Corretora'.
        quantity: Total units/shares after the operation. Must be >= 0.
        average_cost: Average purchase price after the operation. Must be >= 0.
        ticker: Asset ticker. E.g. PETR4, IVVB11, BTC. NULL for fixed income.
        current_price: Current asset price, if known.
    """
    if quantity < 0:
        return "Erro: quantity deve ser >= 0."
    if average_cost < 0:
        return "Erro: average_cost deve ser >= 0."
    if asset_type not in VALID_ASSET_TYPES:
        return f"Tipo inválido: '{asset_type}'. Use: {', '.join(VALID_ASSET_TYPES)}"

    pool = get_pool()

    acct = await _resolve_account(pool, account_name)
    if not acct:
        return f"Conta não encontrada: '{account_name}'."
    account_id, canonical_account = acct

    # Try to find existing holding
    existing = await pool.fetchrow(
        """
        SELECT id FROM investment_holdings
        WHERE user_id = $1 AND account_id = $2 AND name ILIKE $3
        """,
        DEFAULT_USER_ID,
        account_id,
        name,
    )

    if existing:
        row = await pool.fetchrow(
            """
            UPDATE investment_holdings
            SET quantity = $1, average_cost = $2, current_price = COALESCE($3, current_price),
                asset_type = $4, ticker = COALESCE($5, ticker), last_updated_at = NOW()
            WHERE id = $6
            RETURNING id, name, ticker, asset_type, quantity, average_cost, current_price
            """,
            quantity,
            average_cost,
            current_price,
            asset_type,
            ticker,
            existing["id"],
        )
    else:
        row = await pool.fetchrow(
            """
            INSERT INTO investment_holdings
                (user_id, account_id, name, ticker, asset_type, quantity, average_cost, current_price)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            RETURNING id, name, ticker, asset_type, quantity, average_cost, current_price
            """,
            DEFAULT_USER_ID,
            account_id,
            name,
            ticker,
            asset_type,
            quantity,
            average_cost,
            current_price,
        )

    qty = _dec(row["quantity"])
    avg = _dec(row["average_cost"])
    total_invested = qty * avg
    cur = _dec(row["current_price"])
    current_value = qty * cur if cur else None
    return_pct = ((cur - avg) / avg * 100) if cur and avg > 0 else None

    display_name = f"{row['name']}"
    if row["ticker"]:
        display_name += f" ({row['ticker']})"

    lines = [
        f"Posição {'atualizada' if existing else 'criada'}: {display_name} (ID: {row['id']})",
        f"  Tipo: {row['asset_type']}",
        f"  Conta: {canonical_account}",
        f"  Quantidade: {qty}",
        f"  PM: R$ {avg:,.2f} | Investido: R$ {total_invested:,.2f}",
    ]
    if current_value is not None:
        lines.append(f"  Valor atual: R$ {current_value:,.2f}")
    if return_pct is not None:
        sign = "+" if return_pct > 0 else ""
        lines.append(f"  Rentabilidade: {sign}{return_pct:.2f}%")

    return "\n".join(lines)


@tool
@safe_tool_call
async def get_portfolio_summary() -> str:
    """Return the investment portfolio summary: total value, allocation by asset class,
    returns and concentration alerts. Use when the user asks for portfolio analysis.
    """
    pool = get_pool()

    holdings = await pool.fetch(
        """
        SELECT name, ticker, asset_type, quantity, average_cost, current_price
        FROM investment_holdings
        WHERE user_id = $1 AND quantity > 0
        ORDER BY (quantity * COALESCE(current_price, average_cost)) DESC
        """,
        DEFAULT_USER_ID,
    )

    if not holdings:
        return "Nenhum investimento registrado."

    total_invested = 0.0
    total_current = 0.0
    allocation: dict[str, float] = {}
    holding_lines: list[str] = []
    concentration_alerts: list[str] = []

    for h in holdings:
        qty = float(h["quantity"])
        avg = float(h["average_cost"])
        cur = float(h["current_price"]) if h["current_price"] else avg
        invested = qty * avg
        value = qty * cur
        total_invested += invested
        total_current += value
        at = h["asset_type"]
        allocation[at] = allocation.get(at, 0) + value

    for h in holdings:
        qty = float(h["quantity"])
        cur = float(h["current_price"]) if h["current_price"] else float(h["average_cost"])
        avg = float(h["average_cost"])
        value = qty * cur
        pct = (value / total_current * 100) if total_current > 0 else 0
        ret = ((cur - avg) / avg * 100) if avg > 0 else 0
        sign = "+" if ret > 0 else ""
        display = h["name"]
        if h["ticker"]:
            display += f" ({h['ticker']})"
        holding_lines.append(f"  • {display}: R$ {value:,.2f} ({pct:.0f}%) | {sign}{ret:.1f}%")

        if pct > 20:
            concentration_alerts.append(
                f"{display} representa {pct:.0f}% da carteira — acima do limite recomendado de 20%"
            )

    total_return = ((total_current - total_invested) / total_invested * 100) if total_invested > 0 else 0
    sign = "+" if total_return > 0 else ""

    lines = [
        "Resumo da carteira de investimentos\n",
        f"Total investido: R$ {total_invested:,.2f}",
        f"Valor atual: R$ {total_current:,.2f}",
        f"Rentabilidade total: {sign}{total_return:.2f}%",
        "\nAlocação por classe:",
    ]
    for at, val in sorted(allocation.items(), key=lambda x: -x[1]):
        pct = (val / total_current * 100) if total_current > 0 else 0
        lines.append(f"  • {at}: R$ {val:,.2f} ({pct:.0f}%)")

    if concentration_alerts:
        lines.append("\nAlertas de concentração:")
        for alert in concentration_alerts:
            lines.append(f"  ⚠️ {alert}")

    lines.append("\nPosições:")
    lines.extend(holding_lines)

    return "\n".join(lines)


# =============================================================================
# Net Worth
# =============================================================================

@tool
@safe_tool_call
async def get_net_worth(compare_months: int = 3) -> str:
    """Calculate the user's current net worth: total assets (account balances +
    investment market value) minus liabilities. Compares with previous snapshots.

    Args:
        compare_months: Number of previous snapshots for comparison. Defaults to 3.
    """
    pool = get_pool()

    # Bank accounts
    acct_row = await pool.fetchrow(
        """
        SELECT COALESCE(SUM(CASE WHEN current_balance >= 0 THEN current_balance ELSE 0 END), 0) AS assets,
               COALESCE(SUM(CASE WHEN current_balance < 0 THEN ABS(current_balance) ELSE 0 END), 0) AS liabilities
        FROM financial_accounts
        WHERE user_id = $1 AND is_active = TRUE
        """,
        DEFAULT_USER_ID,
    )

    bank_assets = _dec(acct_row["assets"])
    bank_liabilities = _dec(acct_row["liabilities"])

    # Investment value
    inv_row = await pool.fetchrow(
        """
        SELECT COALESCE(SUM(quantity * COALESCE(current_price, average_cost)), 0) AS total
        FROM investment_holdings
        WHERE user_id = $1 AND quantity > 0
        """,
        DEFAULT_USER_ID,
    )
    investment_value = _dec(inv_row["total"])

    total_assets = bank_assets + investment_value
    total_liabilities = bank_liabilities
    net_worth = total_assets - total_liabilities

    # Historical snapshots
    snapshots = await pool.fetch(
        """
        SELECT snapshot_date, net_worth
        FROM net_worth_snapshots
        WHERE user_id = $1
        ORDER BY snapshot_date DESC
        LIMIT $2
        """,
        DEFAULT_USER_ID,
        compare_months,
    )

    lines = [
        "Patrimônio líquido atual\n",
        f"Ativos: R$ {total_assets:,.2f}",
        f"  Contas bancárias: R$ {bank_assets:,.2f}",
        f"  Investimentos: R$ {investment_value:,.2f}",
        f"Passivos: R$ {total_liabilities:,.2f}",
        f"Patrimônio líquido: R$ {net_worth:,.2f}",
    ]

    if snapshots:
        last = _dec(snapshots[0]["net_worth"])
        delta = net_worth - last
        pct = (delta / last * 100) if last > 0 else 0
        sign = "+" if delta > 0 else ""
        lines.append(f"\nvs último snapshot ({snapshots[0]['snapshot_date']}): {sign}R$ {delta:,.2f} ({sign}{pct:.1f}%)")

        lines.append("\nHistórico:")
        for s in snapshots:
            lines.append(f"  • {s['snapshot_date']}: R$ {_dec(s['net_worth']):,.2f}")

    return "\n".join(lines)


@tool
@safe_tool_call
async def snapshot_net_worth(
    total_assets: float,
    total_liabilities: float,
    breakdown: dict | None = None,
) -> str:
    """Save a net worth snapshot for today. One snapshot per day — if one already
    exists for today, it will be updated.

    Args:
        total_assets: Calculated total assets.
        total_liabilities: Calculated total liabilities.
        breakdown: Optional breakdown by category for future analysis.
    """
    net_worth = total_assets - total_liabilities

    pool = get_pool()
    row = await pool.fetchrow(
        """
        INSERT INTO net_worth_snapshots
            (user_id, total_assets, total_liabilities, net_worth, breakdown)
        VALUES ($1, $2, $3, $4, $5)
        ON CONFLICT (user_id, snapshot_date)
        DO UPDATE SET total_assets = $2, total_liabilities = $3,
                      net_worth = $4, breakdown = $5
        RETURNING id, snapshot_date,
                  (xmax = 0) AS is_new
        """,
        DEFAULT_USER_ID,
        total_assets,
        total_liabilities,
        net_worth,
        json.dumps(breakdown or {}),
    )

    action = "criado" if row["is_new"] else "atualizado"
    return (
        f"Snapshot {action} (ID: {row['id']})\n"
        f"  Data: {row['snapshot_date']}\n"
        f"  Patrimônio líquido: R$ {net_worth:,.2f}"
    )


# =============================================================================
# Budget & Analysis
# =============================================================================

@tool
@safe_tool_call
async def suggest_budget_adjustment(
    target_savings: float | None = None,
    months_analyzed: int = 3,
) -> str:
    """Analyze recent spending and suggest budget category adjustments to improve
    the savings rate or reach a specific target. Presents options — never prescribes.

    Args:
        target_savings: Monthly amount to save in BRL. NULL = optimize current rate.
        months_analyzed: Months of history to analyze. Defaults to 3.
    """
    pool = get_pool()

    # Average income and expense over the period
    avg_row = await pool.fetchrow(
        """
        SELECT
            COALESCE(SUM(CASE WHEN transaction_type = 'income' THEN amount ELSE 0 END), 0) / GREATEST($2, 1) AS avg_income,
            COALESCE(SUM(CASE WHEN transaction_type = 'expense' THEN amount ELSE 0 END), 0) / GREATEST($2, 1) AS avg_expense
        FROM transactions
        WHERE user_id = $1
          AND date >= CURRENT_DATE - ($2 || ' months')::interval
        """,
        DEFAULT_USER_ID,
        months_analyzed,
    )

    avg_income = _dec(avg_row["avg_income"])
    avg_expense = _dec(avg_row["avg_expense"])
    current_savings = avg_income - avg_expense
    current_rate = (current_savings / avg_income * 100) if avg_income > 0 else 0

    target = target_savings or current_savings
    monthly_gap = target - current_savings if target > current_savings else 0

    # Spending by category with limits
    cat_rows = await pool.fetch(
        """
        SELECT bc.name, bc.monthly_limit,
               COALESCE(SUM(t.amount), 0) / GREATEST($2, 1) AS avg_monthly
        FROM budget_categories bc
        LEFT JOIN transactions t ON t.category_id = bc.id
            AND t.user_id = $1
            AND t.transaction_type = 'expense'
            AND t.date >= CURRENT_DATE - ($2 || ' months')::interval
        WHERE bc.user_id = $1 AND bc.is_active = TRUE AND bc.category_type = 'expense'
        GROUP BY bc.id, bc.name, bc.monthly_limit
        HAVING COALESCE(SUM(t.amount), 0) > 0
        ORDER BY avg_monthly DESC
        """,
        DEFAULT_USER_ID,
        months_analyzed,
    )

    suggestions: list[str] = []
    total_potential = 0.0

    for c in cat_rows:
        avg_monthly = _dec(c["avg_monthly"])
        limit = _dec(c["monthly_limit"]) if c["monthly_limit"] else None

        if limit and avg_monthly > limit:
            over = avg_monthly - limit
            pct_over = (over / limit * 100)
            suggestions.append(
                f"  • {c['name']}: R$ {avg_monthly:,.2f}/mês (limite: R$ {limit:,.2f})\n"
                f"    {pct_over:.0f}% acima — economia potencial: R$ {over:,.2f}/mês"
            )
            total_potential += over

    target_rate = (target / avg_income * 100) if avg_income > 0 else 0

    lines = [
        f"Análise de orçamento ({months_analyzed} meses)\n",
        f"Renda média mensal: R$ {avg_income:,.2f}",
        f"Despesa média mensal: R$ {avg_expense:,.2f}",
        f"Poupança atual: R$ {current_savings:,.2f}/mês ({current_rate:.0f}%)",
    ]

    if target_savings:
        lines.append(f"Meta de poupança: R$ {target_savings:,.2f}/mês ({target_rate:.0f}%)")
        lines.append(f"Gap mensal: R$ {monthly_gap:,.2f}")

    if suggestions:
        lines.append("\nCategorias acima do limite:")
        lines.extend(suggestions)
        lines.append(f"\nEconomia potencial total: R$ {total_potential:,.2f}/mês")

        remaining = monthly_gap - total_potential
        if remaining > 0 and target_savings:
            lines.append(f"Gap restante após ajustes: R$ {remaining:,.2f}/mês")
        elif target_savings:
            lines.append("Os ajustes sugeridos cobrem o gap necessário.")
    else:
        lines.append("\nNenhuma categoria acima do limite definido.")

    return "\n".join(lines)


@tool
@safe_tool_call
async def analyze_investment_allocation(
    target_profile: str | None = None,
    target_allocation: dict | None = None,
) -> str:
    """Analyze the current portfolio allocation and compare with a target profile
    or custom allocation. Identifies deviations, concentrations and suggests
    rebalancing. Does not recommend specific assets.

    Args:
        target_profile: Reference profile: conservative, moderate or aggressive.
        target_allocation: Custom target allocation. E.g. {"etf": 40, "fii": 20, "fixed_income": 30, "crypto": 10}.
    """
    pool = get_pool()

    holdings = await pool.fetch(
        """
        SELECT name, ticker, asset_type, quantity, average_cost, current_price
        FROM investment_holdings
        WHERE user_id = $1 AND quantity > 0
        """,
        DEFAULT_USER_ID,
    )

    if not holdings:
        return "Nenhum investimento registrado para análise."

    # Calculate current allocation
    total_value = 0.0
    by_type: dict[str, float] = {}
    by_holding: list[dict] = []

    for h in holdings:
        qty = float(h["quantity"])
        price = float(h["current_price"]) if h["current_price"] else float(h["average_cost"])
        value = qty * price
        total_value += value
        at = h["asset_type"]
        by_type[at] = by_type.get(at, 0) + value
        display = h["name"]
        if h["ticker"]:
            display += f" ({h['ticker']})"
        by_holding.append({"name": display, "value": value, "asset_type": at})

    # Determine target
    target: dict[str, int] = {}
    profile_name = "customizada"

    if target_allocation:
        target = target_allocation
        profile_name = "customizada"
    elif target_profile and target_profile in TARGET_PROFILES:
        target = TARGET_PROFILES[target_profile]
        profile_name = target_profile
    else:
        target = TARGET_PROFILES["moderate"]
        profile_name = "moderate (padrão)"

    lines = [f"Análise de alocação — perfil {profile_name}\n"]

    # Current allocation
    lines.append("Alocação atual:")
    for at, val in sorted(by_type.items(), key=lambda x: -x[1]):
        pct = (val / total_value * 100) if total_value > 0 else 0
        target_pct = target.get(at, 0)
        lines.append(f"  • {at}: {pct:.0f}% (R$ {val:,.2f}) — meta: {target_pct}%")

    # Deviations
    deviations: list[str] = []
    for at in set(list(by_type.keys()) + list(target.keys())):
        current_pct = (by_type.get(at, 0) / total_value * 100) if total_value > 0 else 0
        target_pct = target.get(at, 0)
        dev = current_pct - target_pct
        if abs(dev) >= 5:
            action = "reduzir exposição" if dev > 0 else "aumentar exposição"
            sign = "+" if dev > 0 else ""
            deviations.append(f"  • {at}: {sign}{dev:.0f}pp — {action}")

    if deviations:
        lines.append("\nDesvios significativos (>= 5pp):")
        lines.extend(deviations)

    # Concentration alerts
    alerts: list[str] = []
    for h in by_holding:
        pct = (h["value"] / total_value * 100) if total_value > 0 else 0
        if pct > 20:
            alerts.append(f"  ⚠️ {h['name']} representa {pct:.0f}% da carteira")

    if alerts:
        lines.append("\nAlertas de concentração:")
        lines.extend(alerts)

    lines.append(
        "\nOpções de rebalanceamento:\n"
        "  1. Direcionar novos aportes para classes sub-alocadas\n"
        "  2. Venda parcial + reinvestimento (considerar IR sobre ganho de capital)"
    )

    return "\n".join(lines)
