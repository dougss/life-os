"""Unit tests for Life Purpose agent tools — mocked database."""
from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

DEFAULT_USER_ID = "00000000-0000-0000-0000-000000000001"
FAKE_GOAL_ID = str(uuid.uuid4())
FAKE_MILESTONE_ID = str(uuid.uuid4())
FAKE_REFLECTION_ID = str(uuid.uuid4())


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
    with patch("src.agents.life_purpose.tools.get_pool", return_value=mock_pool):
        yield mock_pool


# ---------------------------------------------------------------------------
# create_goal
# ---------------------------------------------------------------------------

class TestCreateGoal:
    async def test_inserts_and_returns_id(self, patch_pool):
        # No life_area_name → area lookup is skipped, only 1 fetchrow (INSERT RETURNING)
        patch_pool.fetchrow.return_value = row(id=FAKE_GOAL_ID, title="Aprender inglês")

        from src.agents.life_purpose.tools import create_goal

        result = await create_goal.ainvoke({
            "title": "Aprender inglês",
            "goal_type": "medium_term",
        })

        assert FAKE_GOAL_ID in result
        assert "Aprender inglês" in result
        assert patch_pool.fetchrow.call_count == 1  # only INSERT, no area lookup

    async def test_resolves_life_area_when_provided(self, patch_pool):
        fake_area_id = str(uuid.uuid4())
        patch_pool.fetchrow.side_effect = [
            row(id=fake_area_id),  # area lookup → found
            row(id=FAKE_GOAL_ID, title="Meta com área"),  # INSERT RETURNING
        ]

        from src.agents.life_purpose.tools import create_goal

        result = await create_goal.ainvoke({
            "title": "Meta com área",
            "life_area_name": "Carreira",
        })

        assert FAKE_GOAL_ID in result
        # Second call (INSERT) should have received the area_id
        insert_call = patch_pool.fetchrow.call_args_list[1]
        assert fake_area_id in insert_call.args


# ---------------------------------------------------------------------------
# list_goals
# ---------------------------------------------------------------------------

class TestListGoals:
    async def test_returns_active_goals(self, patch_pool):
        patch_pool.fetch.return_value = [
            row(title="Meta A", area="Carreira", progress_pct=30.0, goal_type="medium_term"),
            row(title="Meta B", area=None,        progress_pct=70.0, goal_type="short_term"),
        ]

        from src.agents.life_purpose.tools import list_goals

        result = await list_goals.ainvoke({"status": "active"})

        assert "Meta A" in result
        assert "Meta B" in result

    async def test_returns_message_when_empty(self, patch_pool):
        patch_pool.fetch.return_value = []

        from src.agents.life_purpose.tools import list_goals

        result = await list_goals.ainvoke({"status": "active"})

        assert "Nenhuma" in result or "nenhuma" in result


# ---------------------------------------------------------------------------
# update_goal_progress
# ---------------------------------------------------------------------------

class TestUpdateGoalProgress:
    async def test_executes_update(self, patch_pool):
        patch_pool.execute.return_value = "UPDATE 1"

        from src.agents.life_purpose.tools import update_goal_progress

        result = await update_goal_progress.ainvoke({
            "goal_id": FAKE_GOAL_ID,
            "progress_pct": 50.0,
        })

        patch_pool.execute.assert_called_once()
        call_sql = patch_pool.execute.call_args.args[0]
        assert "UPDATE" in call_sql.upper()
        assert "progress_pct" in call_sql
        assert isinstance(result, str)

    async def test_rejects_invalid_progress(self, patch_pool):
        from src.agents.life_purpose.tools import update_goal_progress

        result = await update_goal_progress.ainvoke({
            "goal_id": FAKE_GOAL_ID,
            "progress_pct": 150.0,
        })

        patch_pool.execute.assert_not_called()
        assert "inválido" in result.lower() or "invalid" in result.lower() or "entre" in result.lower()


# ---------------------------------------------------------------------------
# add_milestone
# ---------------------------------------------------------------------------

class TestAddMilestone:
    async def test_inserts_milestone(self, patch_pool):
        patch_pool.fetchrow.return_value = row(id=FAKE_MILESTONE_ID, title="Estudar 1h/dia")

        from src.agents.life_purpose.tools import add_milestone

        result = await add_milestone.ainvoke({
            "goal_id": FAKE_GOAL_ID,
            "title": "Estudar 1h/dia",
        })

        patch_pool.fetchrow.assert_called_once()
        call_sql = patch_pool.fetchrow.call_args.args[0]
        assert "INSERT" in call_sql.upper()
        assert "milestones" in call_sql.lower()
        assert FAKE_MILESTONE_ID in result


# ---------------------------------------------------------------------------
# complete_milestone
# ---------------------------------------------------------------------------

class TestCompleteMilestone:
    async def test_sets_completed_and_timestamp(self, patch_pool):
        patch_pool.execute.return_value = "UPDATE 1"

        from src.agents.life_purpose.tools import complete_milestone

        result = await complete_milestone.ainvoke({"milestone_id": FAKE_MILESTONE_ID})

        patch_pool.execute.assert_called_once()
        call_sql = patch_pool.execute.call_args.args[0]
        assert "is_completed" in call_sql
        assert "completed_at" in call_sql
        assert isinstance(result, str)


# ---------------------------------------------------------------------------
# create_reflection
# ---------------------------------------------------------------------------

class TestCreateReflection:
    async def test_inserts_reflection(self, patch_pool):
        patch_pool.fetchrow.return_value = row(id=FAKE_REFLECTION_ID)

        from src.agents.life_purpose.tools import create_reflection

        result = await create_reflection.ainvoke({
            "content": "Hoje me senti produtivo.",
            "mood_score": 8,
        })

        patch_pool.fetchrow.assert_called_once()
        call_sql = patch_pool.fetchrow.call_args.args[0]
        assert "INSERT" in call_sql.upper()
        assert "reflections" in call_sql.lower()
        assert FAKE_REFLECTION_ID in result

    async def test_accepts_optional_goal_id(self, patch_pool):
        patch_pool.fetchrow.return_value = row(id=FAKE_REFLECTION_ID)

        from src.agents.life_purpose.tools import create_reflection

        result = await create_reflection.ainvoke({
            "content": "Reflexão sobre meta.",
            "mood_score": 7,
            "goal_id": FAKE_GOAL_ID,
        })

        assert FAKE_REFLECTION_ID in result
        # goal_id should appear in the INSERT args
        call_args = patch_pool.fetchrow.call_args.args
        assert FAKE_GOAL_ID in call_args


# ---------------------------------------------------------------------------
# search_reflections
# ---------------------------------------------------------------------------

class TestSearchReflections:
    async def test_returns_matching_reflections(self, patch_pool):
        patch_pool.fetch.return_value = [
            row(content="Procrastinei muito hoje.", created_at="2024-01-01"),
            row(content="Lutei contra a procrastinação.", created_at="2024-01-05"),
        ]

        from src.agents.life_purpose.tools import search_reflections

        result = await search_reflections.ainvoke({"keyword": "procrastin"})

        assert "Procrastinei" in result or "procrastin" in result.lower()
        call_sql = patch_pool.fetch.call_args.args[0]
        assert "ILIKE" in call_sql.upper()

    async def test_returns_message_when_no_results(self, patch_pool):
        patch_pool.fetch.return_value = []

        from src.agents.life_purpose.tools import search_reflections

        result = await search_reflections.ainvoke({"keyword": "xyz_inexistente"})

        assert isinstance(result, str)
        assert len(result) > 0  # must not be empty


# ---------------------------------------------------------------------------
# get_life_dashboard
# ---------------------------------------------------------------------------

class TestGetLifeDashboard:
    async def test_returns_summary_with_counts(self, patch_pool):
        # Simulate: 2 active, 1 completed goals; 3 pending milestones; 1 last reflection
        patch_pool.fetch.side_effect = [
            [  # goal status counts
                row(status="active",    count=2),
                row(status="completed", count=1),
            ],
            [  # pending milestones
                row(title="Marco A", goal_title="Meta X"),
                row(title="Marco B", goal_title="Meta Y"),
                row(title="Marco C", goal_title="Meta X"),
            ],
        ]
        patch_pool.fetchrow.return_value = row(
            content="Reflexão mais recente.",
            created_at="2024-01-10",
        )

        from src.agents.life_purpose.tools import get_life_dashboard

        result = await get_life_dashboard.ainvoke({})

        assert isinstance(result, str)
        assert "active" in result.lower() or "ativ" in result.lower()
        assert "Marco" in result or "marco" in result.lower() or "milestone" in result.lower()
