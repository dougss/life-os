"""Life Purpose agent tools — CRUD for goals, milestones, reflections."""
from __future__ import annotations

import logging

from langchain_core.tools import tool

from src.shared.database import get_pool
from src.shared.tools import parse_date, safe_tool_call

logger = logging.getLogger(__name__)

# Single-tenant: UUID do usuário Douglas (seed em 006_seed_data.sql)
DEFAULT_USER_ID = "00000000-0000-0000-0000-000000000001"


# =============================================================================
# Goals
# =============================================================================

@tool
@safe_tool_call
async def create_goal(
    title: str,
    goal_type: str = "medium_term",
    life_area_name: str | None = None,
    description: str | None = None,
    target_date: str | None = None,
) -> str:
    """Create a new life goal after the user explicitly confirms the title and type.

    Args:
        title: Goal title (confirmed by user, required).
        goal_type: Temporal horizon — short_term (<3 months), medium_term (3–12 months), long_term (>1 year).
        life_area_name: Name of life area to associate (Carreira, Saúde, Finanças, etc.). Optional.
        description: Additional context or motivation for the goal. Optional.
        target_date: Desired completion date in YYYY-MM-DD format. Optional.
    """
    pool = get_pool()

    life_area_id = None
    if life_area_name:
        area_row = await pool.fetchrow(
            "SELECT id FROM life_areas WHERE user_id = $1 AND name ILIKE $2 AND is_active = TRUE",
            DEFAULT_USER_ID,
            life_area_name,
        )
        if area_row:
            life_area_id = area_row["id"]

    row = await pool.fetchrow(
        """
        INSERT INTO goals (user_id, life_area_id, title, description, goal_type, target_date)
        VALUES ($1, $2, $3, $4, $5, $6::date)
        RETURNING id, title
        """,
        DEFAULT_USER_ID,
        life_area_id,
        title,
        description,
        goal_type,
        parse_date(target_date),
    )
    return f"Meta criada: '{row['title']}' (ID: {row['id']})"


@tool
@safe_tool_call
async def list_goals(status: str = "active") -> str:
    """List goals filtered by status. Valid statuses: active, completed, paused, abandoned.

    Args:
        status: Goal status to filter by. Defaults to 'active'.
    """
    pool = get_pool()
    rows = await pool.fetch(
        """
        SELECT g.title, g.goal_type, g.progress_pct, la.name AS area
        FROM goals g
        LEFT JOIN life_areas la ON g.life_area_id = la.id
        WHERE g.user_id = $1 AND g.status = $2 AND g.is_active = TRUE
        ORDER BY g.created_at DESC
        """,
        DEFAULT_USER_ID,
        status,
    )
    if not rows:
        return f"Nenhuma meta com status '{status}'."
    lines = [
        f"- {r['title']} ({r['area'] or 'Sem área'}) — {r['progress_pct']:.0f}% — {r['goal_type']}"
        for r in rows
    ]
    return f"Metas ({status}):\n" + "\n".join(lines)


@tool
@safe_tool_call
async def update_goal_progress(goal_id: str, progress_pct: float) -> str:
    """Update the progress percentage of a goal (0–100).

    Args:
        goal_id: UUID of the goal to update.
        progress_pct: New progress value between 0 and 100.
    """
    if not (0 <= progress_pct <= 100):
        return f"Progresso inválido: {progress_pct}. Deve estar entre 0 e 100."

    pool = get_pool()
    await pool.execute(
        """
        UPDATE goals
        SET progress_pct = $1, updated_at = NOW()
        WHERE id = $2 AND user_id = $3 AND is_active = TRUE
        """,
        progress_pct,
        goal_id,
        DEFAULT_USER_ID,
    )
    return f"Progresso da meta {goal_id} atualizado para {progress_pct:.0f}%."


# =============================================================================
# Milestones
# =============================================================================

@tool
@safe_tool_call
async def add_milestone(
    goal_id: str,
    title: str,
    description: str | None = None,
    target_date: str | None = None,
) -> str:
    """Add a milestone (verifiable step) to an existing goal.

    Args:
        goal_id: UUID of the parent goal.
        title: Milestone title — clear and actionable.
        description: Optional additional details.
        target_date: Optional target date (YYYY-MM-DD).
    """
    pool = get_pool()
    row = await pool.fetchrow(
        """
        INSERT INTO milestones (goal_id, title, description, target_date)
        VALUES ($1, $2, $3, $4::date)
        RETURNING id, title
        """,
        goal_id,
        title,
        description,
        parse_date(target_date),
    )
    return f"Marco criado: '{row['title']}' (ID: {row['id']})"


@tool
@safe_tool_call
async def complete_milestone(milestone_id: str) -> str:
    """Mark a milestone as completed. Only call after the user explicitly confirms completion.

    Args:
        milestone_id: UUID of the milestone to mark as completed.
    """
    pool = get_pool()
    await pool.execute(
        """
        UPDATE milestones
        SET is_completed = TRUE, completed_at = NOW(), updated_at = NOW()
        WHERE id = $1
        """,
        milestone_id,
    )
    return f"Marco {milestone_id} marcado como concluído."


# =============================================================================
# Reflections
# =============================================================================

@tool
@safe_tool_call
async def create_reflection(
    content: str,
    mood_score: int | None = None,
    energy_level: int | None = None,
    goal_id: str | None = None,
    key_insights: list[str] | None = None,
) -> str:
    """Record a free-form reflection. May be linked to a specific goal.

    Args:
        content: Reflection text (required).
        mood_score: Current mood from 1 (very bad) to 10 (excellent). Optional.
        energy_level: Current energy from 1 (exhausted) to 10 (very energized). Optional.
        goal_id: UUID of a goal to link this reflection to. Optional.
        key_insights: List of key insight strings extracted from the reflection. Optional.
    """
    pool = get_pool()
    row = await pool.fetchrow(
        """
        INSERT INTO reflections (user_id, goal_id, content, mood_score, energy_level, key_insights)
        VALUES ($1, $2, $3, $4, $5, $6)
        RETURNING id
        """,
        DEFAULT_USER_ID,
        goal_id,
        content,
        mood_score,
        energy_level,
        key_insights or [],
    )
    parts = [f"Reflexão registrada (ID: {row['id']})"]
    if mood_score:
        parts.append(f"Humor: {mood_score}/10")
    if energy_level:
        parts.append(f"Energia: {energy_level}/10")
    return " | ".join(parts)


@tool
@safe_tool_call
async def search_reflections(keyword: str, limit: int = 5) -> str:
    """Search past reflections by keyword (text search). Semantic search available in Phase 6.

    Args:
        keyword: Word or phrase to search for in reflection content.
        limit: Maximum number of results to return. Defaults to 5.
    """
    pool = get_pool()
    rows = await pool.fetch(
        """
        SELECT content, created_at
        FROM reflections
        WHERE user_id = $1 AND content ILIKE $2
        ORDER BY created_at DESC
        LIMIT $3
        """,
        DEFAULT_USER_ID,
        f"%{keyword}%",
        limit,
    )
    if not rows:
        return f"Nenhuma reflexão encontrada com '{keyword}'."
    lines = [f"[{r['created_at']}]\n{r['content']}" for r in rows]
    return f"Reflexões sobre '{keyword}':\n\n" + "\n\n---\n\n".join(lines)


# =============================================================================
# Dashboard
# =============================================================================

@tool
@safe_tool_call
async def get_life_dashboard() -> str:
    """Return a summary dashboard: goal counts by status, pending milestones, and last reflection.

    Use this when the user asks for an overview of their current life situation.
    """
    pool = get_pool()

    # Goal counts by status
    status_rows = await pool.fetch(
        """
        SELECT status, COUNT(*) AS count
        FROM goals
        WHERE user_id = $1 AND is_active = TRUE
        GROUP BY status
        ORDER BY status
        """,
        DEFAULT_USER_ID,
    )

    # Pending milestones (first 5)
    milestone_rows = await pool.fetch(
        """
        SELECT m.title, g.title AS goal_title
        FROM milestones m
        JOIN goals g ON m.goal_id = g.id
        WHERE g.user_id = $1 AND m.is_completed = FALSE AND m.is_active = TRUE
        ORDER BY m.target_date ASC NULLS LAST, m.created_at ASC
        LIMIT 5
        """,
        DEFAULT_USER_ID,
    )

    # Last reflection
    last_reflection = await pool.fetchrow(
        """
        SELECT content, created_at
        FROM reflections
        WHERE user_id = $1
        ORDER BY created_at DESC
        LIMIT 1
        """,
        DEFAULT_USER_ID,
    )

    sections: list[str] = []

    # Goals section
    if status_rows:
        goal_lines = [f"  • {r['status']}: {r['count']}" for r in status_rows]
        sections.append("📌 Metas:\n" + "\n".join(goal_lines))
    else:
        sections.append("📌 Metas: nenhuma cadastrada.")

    # Milestones section
    if milestone_rows:
        ms_lines = [f"  • {r['title']} (meta: {r['goal_title']})" for r in milestone_rows]
        sections.append("🎯 Próximos marcos:\n" + "\n".join(ms_lines))
    else:
        sections.append("🎯 Marcos: nenhum pendente.")

    # Reflection section
    if last_reflection:
        sections.append(
            f"💭 Última reflexão ({last_reflection['created_at']}):\n"
            f"  {last_reflection['content'][:120]}..."
        )
    else:
        sections.append("💭 Reflexões: nenhuma registrada ainda.")

    return "\n\n".join(sections)
