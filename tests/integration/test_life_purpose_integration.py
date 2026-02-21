"""Integration tests for Life Purpose tools — runs against real PostgreSQL.

Requirements: make up && make db-migrate
Run: make test-int  (or: uv run pytest tests/integration/ -v --timeout=60 -m integration)
"""
from __future__ import annotations

import asyncpg
import pytest

DEFAULT_USER_ID = "00000000-0000-0000-0000-000000000001"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
async def db_pool():
    """Initialize a real asyncpg pool and wire it into get_pool()."""
    import src.shared.database as db_mod
    from src.shared.settings import get_settings

    settings = get_settings()
    pool = await asyncpg.create_pool(settings.DATABASE_URI)
    db_mod._pool = pool
    yield pool
    await pool.close()
    db_mod._pool = None


@pytest.fixture(autouse=True)
async def clean_db(db_pool):
    """Delete test-user data before each test so tests are independent."""
    async with db_pool.acquire() as conn:
        # reflections first (goal_id is SET NULL on delete, but cleaner to clear explicitly)
        await conn.execute(
            "DELETE FROM reflections WHERE user_id = $1", DEFAULT_USER_ID
        )
        # goals cascade to milestones (ON DELETE CASCADE)
        await conn.execute(
            "DELETE FROM goals WHERE user_id = $1", DEFAULT_USER_ID
        )
    yield


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytest.mark.integration
async def test_create_goal_persists_in_db(db_pool):
    from src.agents.life_purpose.tools import create_goal

    result = await create_goal.ainvoke({
        "title": "Aprender piano",
        "goal_type": "long_term",
        "life_area_name": "Aprendizado",
    })

    assert "Aprender piano" in result

    row = await db_pool.fetchrow(
        "SELECT * FROM goals WHERE user_id = $1 AND title = $2",
        DEFAULT_USER_ID,
        "Aprender piano",
    )
    assert row is not None
    assert row["goal_type"] == "long_term"
    assert row["status"] == "active"
    assert row["life_area_id"] is not None  # resolved from "Aprendizado"


@pytest.mark.integration
async def test_list_goals_returns_created(db_pool):
    await db_pool.execute(
        """
        INSERT INTO goals (user_id, title, goal_type) VALUES
        ($1, 'Meta Alpha', 'short_term'),
        ($1, 'Meta Beta',  'medium_term')
        """,
        DEFAULT_USER_ID,
    )

    from src.agents.life_purpose.tools import list_goals

    result = await list_goals.ainvoke({"status": "active"})

    assert "Meta Alpha" in result
    assert "Meta Beta" in result


@pytest.mark.integration
async def test_list_goals_empty_returns_message(db_pool):
    from src.agents.life_purpose.tools import list_goals

    result = await list_goals.ainvoke({"status": "active"})

    assert "Nenhuma" in result or "nenhuma" in result


@pytest.mark.integration
async def test_add_milestone_to_goal(db_pool):
    goal_row = await db_pool.fetchrow(
        """
        INSERT INTO goals (user_id, title, goal_type)
        VALUES ($1, 'Goal com Marco', 'medium_term')
        RETURNING id
        """,
        DEFAULT_USER_ID,
    )
    goal_id = str(goal_row["id"])

    from src.agents.life_purpose.tools import add_milestone

    result = await add_milestone.ainvoke({
        "goal_id": goal_id,
        "title": "Fazer primeira aula",
    })

    assert "Fazer primeira aula" in result

    ms_row = await db_pool.fetchrow(
        "SELECT * FROM milestones WHERE goal_id = $1",
        goal_row["id"],
    )
    assert ms_row is not None
    assert ms_row["title"] == "Fazer primeira aula"
    assert ms_row["is_completed"] is False
    assert ms_row["completed_at"] is None


@pytest.mark.integration
async def test_complete_milestone_sets_timestamp(db_pool):
    goal_row = await db_pool.fetchrow(
        """
        INSERT INTO goals (user_id, title, goal_type)
        VALUES ($1, 'Goal Milestone Complete', 'short_term')
        RETURNING id
        """,
        DEFAULT_USER_ID,
    )
    ms_row = await db_pool.fetchrow(
        "INSERT INTO milestones (goal_id, title) VALUES ($1, 'Marco para concluir') RETURNING id",
        goal_row["id"],
    )
    milestone_id = str(ms_row["id"])

    from src.agents.life_purpose.tools import complete_milestone

    await complete_milestone.ainvoke({"milestone_id": milestone_id})

    updated = await db_pool.fetchrow(
        "SELECT is_completed, completed_at FROM milestones WHERE id = $1",
        ms_row["id"],
    )
    assert updated["is_completed"] is True
    assert updated["completed_at"] is not None


@pytest.mark.integration
async def test_update_goal_progress_persists(db_pool):
    goal_row = await db_pool.fetchrow(
        """
        INSERT INTO goals (user_id, title, goal_type)
        VALUES ($1, 'Goal Progresso', 'medium_term')
        RETURNING id
        """,
        DEFAULT_USER_ID,
    )
    goal_id = str(goal_row["id"])

    from src.agents.life_purpose.tools import update_goal_progress

    result = await update_goal_progress.ainvoke({"goal_id": goal_id, "progress_pct": 42.0})

    assert "42" in result

    updated = await db_pool.fetchrow(
        "SELECT progress_pct FROM goals WHERE id = $1",
        goal_row["id"],
    )
    assert updated["progress_pct"] == pytest.approx(42.0)


@pytest.mark.integration
async def test_create_reflection_with_mood(db_pool):
    from src.agents.life_purpose.tools import create_reflection

    result = await create_reflection.ainvoke({
        "content": "Hoje percebi que devo priorizar aprendizado constante.",
        "mood_score": 7,
        "energy_level": 8,
    })

    assert "7" in result  # mood_score

    row = await db_pool.fetchrow(
        """
        SELECT * FROM reflections
        WHERE user_id = $1
        ORDER BY created_at DESC
        LIMIT 1
        """,
        DEFAULT_USER_ID,
    )
    assert row is not None
    assert row["mood_score"] == 7
    assert row["energy_level"] == 8
    assert "aprendizado" in row["content"].lower()


@pytest.mark.integration
async def test_search_reflections_finds_keyword(db_pool):
    # Insert directly
    await db_pool.execute(
        """
        INSERT INTO reflections (user_id, content) VALUES
        ($1, 'Hoje lutei contra a procrastinação no trabalho.'),
        ($1, 'Dia produtivo, sem procrastinar nada.'),
        ($1, 'Reflexão sem a palavra especial.')
        """,
        DEFAULT_USER_ID,
    )

    from src.agents.life_purpose.tools import search_reflections

    result = await search_reflections.ainvoke({"keyword": "procrastin"})

    assert "procrastin" in result.lower()
    assert "Reflexão sem a palavra especial" not in result


@pytest.mark.integration
async def test_get_life_dashboard_format(db_pool):
    await db_pool.execute(
        """
        INSERT INTO goals (user_id, title, goal_type, status) VALUES
        ($1, 'Meta Ativa 1',  'short_term',  'active'),
        ($1, 'Meta Ativa 2',  'medium_term', 'active'),
        ($1, 'Meta Concluída','long_term',   'completed')
        """,
        DEFAULT_USER_ID,
    )

    from src.agents.life_purpose.tools import get_life_dashboard

    result = await get_life_dashboard.ainvoke({})

    assert isinstance(result, str)
    assert len(result) > 0
    # Must show goal counts by status
    assert "active" in result.lower() or "ativ" in result.lower()
    assert "completed" in result.lower() or "conclu" in result.lower()
    # 2 active goals should appear somewhere
    assert "2" in result
