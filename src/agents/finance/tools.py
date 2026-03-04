"""Finance agent tools — read from finAI + Life OS goals/snapshots.

finAI tools query the finAI Supabase database (port 5433) in READ-ONLY mode.
Life OS tools (goals, snapshots) write to the Life OS database (port 5432).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from decimal import Decimal

from langchain_core.tools import tool

from src.shared.database import get_pool
from src.shared.finai_database import get_finai_pool, get_finai_user_id
from src.shared.tools import parse_date, safe_tool_call

logger = logging.getLogger(__name__)

DEFAULT_USER_ID = "00000000-0000-0000-0000-000000000001"

TARGET_PROFILES: dict[str, dict[str, int]] = {
    "conservative": {"fixed_income": 50, "fii": 20, "etf": 15, "stock": 10, "crypto": 0, "other": 5},
    "moderate": {"fixed_income": 30, "fii": 20, "etf": 25, "stock": 20, "crypto": 5, "other": 0},
    "aggressive": {"fixed_income": 10, "fii": 15, "etf": 30, "stock": 30, "crypto": 10, "other": 5},
}


def _dec(v: Decimal | None) -> float | None:
    """Convert Decimal to float for display, preserving None."""
    return float(v) if v is not None else None


# =============================================================================
# finAI READ tools — query the finAI Supabase database
# =============================================================================

@tool
@safe_tool_call
async def get_monthly_summary(month: str | None = None) -> str:
    """Return the financial summary for a month: total income (revenues), total
    expenses (transactions), balance and savings rate. Compares with the previous
    month to identify trends. Data comes from finAI.

    Args:
        month: Month in YYYY-MM format. Defaults to current month.
    """
    if month is None:
        month = datetime.now().strftime("%Y-%m")
    if len(month) != 7 or month[4] != "-":
        return f"Formato inválido: '{month}'. Use YYYY-MM."

    pool = get_finai_pool()
    user_id = await get_finai_user_id()

    # Expenses (transactions.value is always positive = expense)
    exp_row = await pool.fetchrow(
        """
        SELECT COALESCE(SUM(value), 0) AS total, COUNT(*) AS cnt
        FROM transactions
        WHERE user_id = $1 AND to_char(COALESCE(purchase_date, due_date), 'YYYY-MM') = $2
        """,
        user_id,
        month,
    )

    # Income (revenues with status = 'received')
    inc_row = await pool.fetchrow(
        """
        SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS cnt
        FROM revenues
        WHERE user_id = $1 AND to_char(due_date, 'YYYY-MM') = $2 AND status = 'received'
        """,
        user_id,
        month,
    )

    expenses = _dec(exp_row["total"])
    exp_count = exp_row["cnt"]
    income = _dec(inc_row["total"])
    inc_count = inc_row["cnt"]
    balance = income - expenses
    savings_rate = (balance / income * 100) if income > 0 else 0

    # Top expense categories
    cat_rows = await pool.fetch(
        """
        SELECT c.name, c.color, SUM(t.value) AS total, COUNT(*) AS cnt
        FROM transactions t
        JOIN categories c ON t.category_id = c.id
        WHERE t.user_id = $1 AND to_char(COALESCE(t.purchase_date, t.due_date), 'YYYY-MM') = $2
        GROUP BY c.name, c.color
        ORDER BY total DESC
        LIMIT 5
        """,
        user_id,
        month,
    )

    # Previous month comparison
    year, mon = int(month[:4]), int(month[5:7])
    if mon == 1:
        prev_month = f"{year - 1}-12"
    else:
        prev_month = f"{year}-{mon - 1:02d}"

    prev_exp = await pool.fetchrow(
        """
        SELECT COALESCE(SUM(value), 0) AS total
        FROM transactions
        WHERE user_id = $1 AND to_char(COALESCE(purchase_date, due_date), 'YYYY-MM') = $2
        """,
        user_id,
        prev_month,
    )
    prev_inc = await pool.fetchrow(
        """
        SELECT COALESCE(SUM(amount), 0) AS total
        FROM revenues
        WHERE user_id = $1 AND to_char(due_date, 'YYYY-MM') = $2 AND status = 'received'
        """,
        user_id,
        prev_month,
    )

    prev_expenses = _dec(prev_exp["total"])
    prev_income = _dec(prev_inc["total"])
    prev_balance = prev_income - prev_expenses
    prev_savings_rate = (prev_balance / prev_income * 100) if prev_income > 0 else 0

    lines = [
        f"Resumo financeiro — {month}\n",
        f"Receitas: R$ {income:,.2f} ({inc_count} entradas)",
        f"Despesas: R$ {expenses:,.2f} ({exp_count} transações)",
        f"Saldo: R$ {balance:,.2f}",
        f"Taxa de poupança: {savings_rate:.0f}%",
    ]

    if cat_rows:
        lines.append("\nTop categorias de despesa:")
        for c in cat_rows:
            total = _dec(c["total"])
            pct = (total / expenses * 100) if expenses > 0 else 0
            lines.append(f"  • {c['name']}: R$ {total:,.2f} ({pct:.0f}%) — {c['cnt']} transações")

    if prev_expenses > 0 or prev_income > 0:
        exp_delta = expenses - prev_expenses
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
async def get_spending_by_category(month: str | None = None, limit: int = 10) -> str:
    """Return spending breakdown by category with percentage of total. Data from finAI.

    Args:
        month: Month in YYYY-MM format. Defaults to current month.
        limit: Max categories to show. Defaults to 10.
    """
    if month is None:
        month = datetime.now().strftime("%Y-%m")
    if len(month) != 7 or month[4] != "-":
        return f"Formato inválido: '{month}'. Use YYYY-MM."

    pool = get_finai_pool()
    user_id = await get_finai_user_id()

    rows = await pool.fetch(
        """
        SELECT c.name, c.color, SUM(t.value) AS total, COUNT(*) AS cnt
        FROM transactions t
        JOIN categories c ON t.category_id = c.id
        WHERE t.user_id = $1 AND to_char(COALESCE(t.purchase_date, t.due_date), 'YYYY-MM') = $2
        GROUP BY c.name, c.color
        ORDER BY total DESC
        LIMIT $3
        """,
        user_id,
        month,
        limit,
    )

    if not rows:
        return f"Nenhuma transação encontrada em {month}."

    grand_total = sum(_dec(r["total"]) for r in rows)

    # Uncategorized transactions
    uncat_row = await pool.fetchrow(
        """
        SELECT COALESCE(SUM(value), 0) AS total, COUNT(*) AS cnt
        FROM transactions
        WHERE user_id = $1 AND to_char(COALESCE(purchase_date, due_date), 'YYYY-MM') = $2 AND category_id IS NULL
        """,
        user_id,
        month,
    )
    uncat_total = _dec(uncat_row["total"])
    if uncat_total > 0:
        grand_total += uncat_total

    lines = [f"Gastos por categoria — {month}\n"]
    lines.append(f"Total geral: R$ {grand_total:,.2f}\n")

    for r in rows:
        total = _dec(r["total"])
        pct = (total / grand_total * 100) if grand_total > 0 else 0
        lines.append(f"  • {r['name']}: R$ {total:,.2f} ({pct:.0f}%) — {r['cnt']} transações")

    if uncat_total > 0:
        pct = (uncat_total / grand_total * 100) if grand_total > 0 else 0
        lines.append(f"  • Sem categoria: R$ {uncat_total:,.2f} ({pct:.0f}%) — {uncat_row['cnt']} transações")

    return "\n".join(lines)


@tool
@safe_tool_call
async def get_credit_card_summary(month: str | None = None) -> str:
    """Return credit card invoice summary for a month. Data from finAI.

    Args:
        month: Month in YYYY-MM format. Defaults to current month.
    """
    if month is None:
        month = datetime.now().strftime("%Y-%m")
    if len(month) != 7 or month[4] != "-":
        return f"Formato inválido: '{month}'. Use YYYY-MM."

    year_int = int(month[:4])
    month_int = int(month[5:7])

    pool = get_finai_pool()
    user_id = await get_finai_user_id()

    rows = await pool.fetch(
        """
        SELECT cc.name AS card_name, cci.amount, cci.paid
        FROM credit_card_invoices cci
        JOIN credit_cards cc ON cci.credit_card_id = cc.id
        WHERE cc.user_id = $1 AND cci.month = $2 AND cci.year = $3
        ORDER BY cci.amount DESC
        """,
        user_id,
        month_int,
        year_int,
    )

    if not rows:
        return f"Nenhuma fatura de cartão encontrada em {month}."

    total = sum(_dec(r["amount"]) for r in rows)
    total_paid = sum(_dec(r["amount"]) for r in rows if r["paid"])
    total_pending = total - total_paid

    lines = [
        f"Faturas de cartão — {month}\n",
        f"Total: R$ {total:,.2f} (pago: R$ {total_paid:,.2f} | pendente: R$ {total_pending:,.2f})\n",
    ]

    for r in rows:
        amt = _dec(r["amount"])
        status = "Pago" if r["paid"] else "Pendente"
        lines.append(f"  • {r['card_name']}: R$ {amt:,.2f} — {status}")

    # Also show transactions on credit cards this month
    tx_rows = await pool.fetch(
        """
        SELECT cc.name AS card_name, COUNT(*) AS cnt, SUM(t.value) AS total
        FROM transactions t
        JOIN credit_cards cc ON t.credit_card_id = cc.id
        WHERE t.user_id = $1 AND to_char(COALESCE(t.purchase_date, t.due_date), 'YYYY-MM') = $2
        GROUP BY cc.name
        ORDER BY total DESC
        """,
        user_id,
        month,
    )

    if tx_rows:
        lines.append("\nTransações no cartão este mês:")
        for tx in tx_rows:
            lines.append(f"  • {tx['card_name']}: {tx['cnt']} compras, R$ {_dec(tx['total']):,.2f}")

    return "\n".join(lines)


@tool
@safe_tool_call
async def get_investment_portfolio() -> str:
    """Return the active investment portfolio from finAI: positions, returns,
    allocation by type. Uses the investment_dashboard view if available.
    """
    pool = get_finai_pool()
    user_id = await get_finai_user_id()

    # Try the dashboard view first
    try:
        view_rows = await pool.fetch(
            "SELECT * FROM investment_dashboard WHERE user_id = $1",
            user_id,
        )
        if view_rows:
            lines = ["Portfolio de investimentos (via dashboard)\n"]
            for r in view_rows:
                lines.append(f"  • {dict(r)}")
            return "\n".join(lines)
    except Exception:
        pass  # View may not exist, fall back to direct query

    rows = await pool.fetch(
        """
        SELECT i.name, it.name AS type_name, i.initial_amount, i.current_amount,
               i.institution, i.start_date
        FROM investments i
        LEFT JOIN investment_types it ON i.type_id = it.id
        WHERE i.user_id = $1 AND i.is_active = true
        ORDER BY i.current_amount DESC
        """,
        user_id,
    )

    if not rows:
        return "Nenhum investimento ativo encontrado no finAI."

    total_initial = 0.0
    total_current = 0.0
    by_type: dict[str, float] = {}

    for r in rows:
        initial = _dec(r["initial_amount"]) or 0
        current = _dec(r["current_amount"]) or 0
        total_initial += initial
        total_current += current
        t = r["type_name"] or "Outros"
        by_type[t] = by_type.get(t, 0) + current

    total_return = ((total_current - total_initial) / total_initial * 100) if total_initial > 0 else 0
    sign = "+" if total_return > 0 else ""

    lines = [
        "Portfolio de investimentos\n",
        f"Total investido: R$ {total_initial:,.2f}",
        f"Valor atual: R$ {total_current:,.2f}",
        f"Rentabilidade: {sign}{total_return:.2f}%",
        "\nAlocação por tipo:",
    ]

    for t, val in sorted(by_type.items(), key=lambda x: -x[1]):
        pct = (val / total_current * 100) if total_current > 0 else 0
        lines.append(f"  • {t}: R$ {val:,.2f} ({pct:.0f}%)")

    lines.append("\nPosições:")
    for r in rows:
        initial = _dec(r["initial_amount"]) or 0
        current = _dec(r["current_amount"]) or 0
        ret = ((current - initial) / initial * 100) if initial > 0 else 0
        sign = "+" if ret > 0 else ""
        t = r["type_name"] or "Outros"
        lines.append(
            f"  • {r['name']} ({t}) — {r['institution'] or 'N/A'}\n"
            f"    Investido: R$ {initial:,.2f} | Atual: R$ {current:,.2f} | {sign}{ret:.2f}%"
        )

    return "\n".join(lines)


@tool
@safe_tool_call
async def get_subscriptions_summary() -> str:
    """Return active subscriptions and total monthly cost from finAI."""
    pool = get_finai_pool()
    user_id = await get_finai_user_id()

    rows = await pool.fetch(
        """
        SELECT name, expected_amount, frequency
        FROM subscriptions
        WHERE user_id = $1 AND active = true
        ORDER BY expected_amount DESC
        """,
        user_id,
    )

    if not rows:
        return "Nenhuma assinatura ativa encontrada no finAI."

    total_monthly = 0.0
    lines_list: list[str] = []

    for r in rows:
        amt = _dec(r["expected_amount"]) or 0
        freq = r["frequency"]

        # Normalize to monthly cost
        if freq == "weekly":
            monthly = amt * 4.33
        elif freq == "annual":
            monthly = amt / 12
        else:
            monthly = amt

        total_monthly += monthly
        lines_list.append(f"  • {r['name']}: R$ {amt:,.2f}/{freq} (≈ R$ {monthly:,.2f}/mês)")

    lines = [
        f"Assinaturas ativas — {len(rows)} total\n",
        f"Custo mensal estimado: R$ {total_monthly:,.2f}\n",
    ]
    lines.extend(lines_list)

    return "\n".join(lines)


@tool
@safe_tool_call
async def get_spending_trend(months: int = 6) -> str:
    """Return spending trend over the last N months: total per month, average,
    highest/lowest month. Data from finAI.

    Args:
        months: Number of months to analyze. Defaults to 6.
    """
    if months < 1 or months > 24:
        return "Erro: months deve estar entre 1 e 24."

    pool = get_finai_pool()
    user_id = await get_finai_user_id()

    rows = await pool.fetch(
        """
        SELECT to_char(COALESCE(purchase_date, due_date), 'YYYY-MM') AS month, SUM(value) AS total, COUNT(*) AS cnt
        FROM transactions
        WHERE user_id = $1 AND COALESCE(purchase_date, due_date) >= CURRENT_DATE - ($2 || ' months')::interval
        GROUP BY to_char(COALESCE(purchase_date, due_date), 'YYYY-MM')
        ORDER BY month
        """,
        user_id,
        str(months),
    )

    if not rows:
        return f"Nenhuma transação encontrada nos últimos {months} meses."

    totals = [_dec(r["total"]) for r in rows]
    avg = sum(totals) / len(totals)
    max_idx = totals.index(max(totals))
    min_idx = totals.index(min(totals))

    # Trend: compare first half vs second half
    mid = len(totals) // 2
    if mid > 0:
        first_half_avg = sum(totals[:mid]) / mid
        second_half_avg = sum(totals[mid:]) / (len(totals) - mid)
        trend_pct = ((second_half_avg - first_half_avg) / first_half_avg * 100) if first_half_avg > 0 else 0
        if trend_pct > 5:
            trend = f"Tendência de ALTA ({trend_pct:+.0f}%)"
        elif trend_pct < -5:
            trend = f"Tendência de QUEDA ({trend_pct:+.0f}%)"
        else:
            trend = "Estável"
    else:
        trend = "Dados insuficientes para tendência"

    lines = [
        f"Tendência de gastos — últimos {months} meses\n",
        f"Média mensal: R$ {avg:,.2f}",
        f"Maior mês: {rows[max_idx]['month']} — R$ {totals[max_idx]:,.2f}",
        f"Menor mês: {rows[min_idx]['month']} — R$ {totals[min_idx]:,.2f}",
        f"Tendência: {trend}\n",
    ]

    for r in rows:
        total = _dec(r["total"])
        bar_len = int((total / max(totals)) * 20) if max(totals) > 0 else 0
        bar = "█" * bar_len
        lines.append(f"  {r['month']}: R$ {total:>10,.2f} {bar} ({r['cnt']} tx)")

    return "\n".join(lines)


# =============================================================================
# Life OS tools — write to Life OS database (port 5432)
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


@tool
@safe_tool_call
async def get_net_worth(compare_months: int = 3) -> str:
    """Calculate net worth by combining finAI investment data with Life OS snapshots.

    Args:
        compare_months: Number of previous snapshots for comparison. Defaults to 3.
    """
    life_pool = get_pool()

    # Get investment total from finAI
    investment_value = 0.0
    try:
        finai_pool = get_finai_pool()
        user_id = await get_finai_user_id()
        inv_row = await finai_pool.fetchrow(
            """
            SELECT COALESCE(SUM(current_amount), 0) AS total
            FROM investments
            WHERE user_id = $1 AND is_active = true
            """,
            user_id,
        )
        investment_value = _dec(inv_row["total"])
    except Exception:
        logger.warning("Could not fetch finAI investments for net worth")

    # Get account balances from Life OS (if any)
    acct_row = await life_pool.fetchrow(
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

    total_assets = bank_assets + investment_value
    total_liabilities = bank_liabilities
    net_worth = total_assets - total_liabilities

    # Historical snapshots from Life OS
    snapshots = await life_pool.fetch(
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
        f"  Contas bancárias (Life OS): R$ {bank_assets:,.2f}",
        f"  Investimentos (finAI): R$ {investment_value:,.2f}",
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


@tool
@safe_tool_call
async def suggest_budget_adjustment(
    target_savings: float | None = None,
    months_analyzed: int = 3,
) -> str:
    """Analyze recent spending from finAI and suggest areas for reduction.
    Uses real transaction data from finAI.

    Args:
        target_savings: Monthly target savings in BRL. NULL = just analyze.
        months_analyzed: Months of history to analyze. Defaults to 3.
    """
    pool = get_finai_pool()
    user_id = await get_finai_user_id()

    # Average income and expense over the period
    avg_row = await pool.fetchrow(
        """
        SELECT
            COALESCE(
                (SELECT SUM(amount) FROM revenues
                 WHERE user_id = $1 AND due_date >= CURRENT_DATE - ($2 || ' months')::interval
                 AND status = 'received'),
            0) / GREATEST($2, 1) AS avg_income,
            COALESCE(
                (SELECT SUM(value) FROM transactions
                 WHERE user_id = $1 AND COALESCE(purchase_date, due_date) >= CURRENT_DATE - ($2 || ' months')::interval),
            0) / GREATEST($2, 1) AS avg_expense
        """,
        user_id,
        months_analyzed,
    )

    avg_income = _dec(avg_row["avg_income"])
    avg_expense = _dec(avg_row["avg_expense"])
    current_savings = avg_income - avg_expense
    current_rate = (current_savings / avg_income * 100) if avg_income > 0 else 0

    target = target_savings or current_savings
    monthly_gap = target - current_savings if target > current_savings else 0

    # Spending by category
    cat_rows = await pool.fetch(
        """
        SELECT c.name, SUM(t.value) / GREATEST($2, 1) AS avg_monthly, COUNT(*) AS cnt
        FROM transactions t
        JOIN categories c ON t.category_id = c.id
        WHERE t.user_id = $1 AND COALESCE(t.purchase_date, t.due_date) >= CURRENT_DATE - ($2 || ' months')::interval
        GROUP BY c.name
        HAVING SUM(t.value) > 0
        ORDER BY avg_monthly DESC
        """,
        user_id,
        months_analyzed,
    )

    lines = [
        f"Análise de orçamento ({months_analyzed} meses de dados do finAI)\n",
        f"Renda média mensal: R$ {avg_income:,.2f}",
        f"Despesa média mensal: R$ {avg_expense:,.2f}",
        f"Poupança atual: R$ {current_savings:,.2f}/mês ({current_rate:.0f}%)",
    ]

    if target_savings:
        target_rate = (target_savings / avg_income * 100) if avg_income > 0 else 0
        lines.append(f"Meta de poupança: R$ {target_savings:,.2f}/mês ({target_rate:.0f}%)")
        lines.append(f"Gap mensal: R$ {monthly_gap:,.2f}")

    if cat_rows:
        lines.append("\nGastos médios por categoria (maiores para menores):")
        for c in cat_rows:
            avg_m = _dec(c["avg_monthly"])
            pct = (avg_m / avg_expense * 100) if avg_expense > 0 else 0
            lines.append(f"  • {c['name']}: R$ {avg_m:,.2f}/mês ({pct:.0f}% do total)")

    if monthly_gap > 0:
        lines.append(f"\nPara atingir a meta, é necessário reduzir R$ {monthly_gap:,.2f}/mês.")
        lines.append("Analise as categorias acima e identifique onde cortar.")

    return "\n".join(lines)


@tool
@safe_tool_call
async def analyze_investment_allocation(
    target_profile: str | None = None,
    target_allocation: dict | None = None,
) -> str:
    """Analyze investment allocation from finAI and compare with a target profile.
    Does not recommend specific assets.

    Args:
        target_profile: Reference profile: conservative, moderate or aggressive.
        target_allocation: Custom target allocation percentages by type name.
    """
    pool = get_finai_pool()
    user_id = await get_finai_user_id()

    rows = await pool.fetch(
        """
        SELECT i.name, it.name AS type_name, i.current_amount
        FROM investments i
        LEFT JOIN investment_types it ON i.type_id = it.id
        WHERE i.user_id = $1 AND i.is_active = true
        """,
        user_id,
    )

    if not rows:
        return "Nenhum investimento ativo no finAI para análise."

    total_value = 0.0
    by_type: dict[str, float] = {}

    for r in rows:
        val = _dec(r["current_amount"]) or 0
        total_value += val
        t = r["type_name"] or "Outros"
        by_type[t] = by_type.get(t, 0) + val

    # Determine target
    target: dict[str, int] = {}
    profile_name = "customizada"

    if target_allocation:
        target = target_allocation
    elif target_profile and target_profile in TARGET_PROFILES:
        target = TARGET_PROFILES[target_profile]
        profile_name = target_profile
    else:
        target = TARGET_PROFILES["moderate"]
        profile_name = "moderate (padrão)"

    lines = [f"Análise de alocação — perfil {profile_name}\n"]
    lines.append(f"Valor total: R$ {total_value:,.2f}\n")

    lines.append("Alocação atual:")
    for t, val in sorted(by_type.items(), key=lambda x: -x[1]):
        pct = (val / total_value * 100) if total_value > 0 else 0
        # Try to match type name to target key
        target_pct = target.get(t, target.get(t.lower().replace(" ", "_"), 0))
        lines.append(f"  • {t}: {pct:.0f}% (R$ {val:,.2f}) — meta: {target_pct}%")

    # Deviations
    deviations: list[str] = []
    all_types = set(list(by_type.keys()) + [k for k in target.keys()])
    for t in all_types:
        current_pct = (by_type.get(t, 0) / total_value * 100) if total_value > 0 else 0
        target_pct = target.get(t, target.get(t.lower().replace(" ", "_"), 0))
        dev = current_pct - target_pct
        if abs(dev) >= 5:
            action = "reduzir exposição" if dev > 0 else "aumentar exposição"
            deviations.append(f"  • {t}: {dev:+.0f}pp — {action}")

    if deviations:
        lines.append("\nDesvios significativos (>= 5pp):")
        lines.extend(deviations)

    lines.append(
        "\nOpções de rebalanceamento:\n"
        "  1. Direcionar novos aportes para classes sub-alocadas\n"
        "  2. Venda parcial + reinvestimento (considerar IR sobre ganho de capital)"
    )

    return "\n".join(lines)
