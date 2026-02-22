"""Human-in-the-loop middleware for tool confirmation via interrupt()."""
from __future__ import annotations

from langchain.agents.middleware import HumanInTheLoopMiddleware

# Tools that modify important data and require user approval before execution.
# Read-only tools (dashboards, queries, history) are auto-approved.
TOOLS_REQUIRING_CONFIRMATION: set[str] = {
    "create_goal",
    "create_reflection",
    "log_transaction",
    "update_holding",
    "create_financial_goal",
    "create_diet_plan",
}


def create_hitl_middleware() -> HumanInTheLoopMiddleware:
    """Create a HumanInTheLoopMiddleware configured for destructive tools.

    Tools in TOOLS_REQUIRING_CONFIRMATION will interrupt execution and
    request human approval (approve/edit/reject) before proceeding.
    All other tools are auto-approved.

    Returns:
        Configured HumanInTheLoopMiddleware instance.
    """
    interrupt_on = {name: True for name in TOOLS_REQUIRING_CONFIRMATION}
    return HumanInTheLoopMiddleware(interrupt_on=interrupt_on)
