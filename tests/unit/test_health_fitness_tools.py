"""Unit tests for Health & Fitness agent tools — mocked database."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

FAKE_WORKOUT_ID = str(uuid.uuid4())
FAKE_EXERCISE_ID = str(uuid.uuid4())
FAKE_MEASUREMENT_ID = str(uuid.uuid4())
FAKE_MEAL_ID = str(uuid.uuid4())
FAKE_PLAN_ID = str(uuid.uuid4())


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
    with patch("src.agents.health_fitness.tools.get_pool", return_value=mock_pool):
        yield mock_pool


# ---------------------------------------------------------------------------
# log_workout
# ---------------------------------------------------------------------------

class TestLogWorkout:
    async def test_inserts_and_returns_id(self, patch_pool):
        started = datetime(2026, 2, 22, 7, 0, tzinfo=timezone.utc)
        patch_pool.fetchrow.return_value = row(
            id=FAKE_WORKOUT_ID, title="Push A", workout_type="strength", started_at=started,
        )

        from src.agents.health_fitness.tools import log_workout

        result = await log_workout.ainvoke({
            "workout_type": "strength",
            "title": "Push A",
        })

        assert FAKE_WORKOUT_ID in result
        assert "strength" in result
        patch_pool.fetchrow.assert_called_once()

    async def test_rejects_invalid_workout_type(self, patch_pool):
        from src.agents.health_fitness.tools import log_workout

        result = await log_workout.ainvoke({"workout_type": "invalid_type"})

        assert "inválido" in result.lower() or "invalid" in result.lower()
        patch_pool.fetchrow.assert_not_called()


# ---------------------------------------------------------------------------
# add_exercise_set
# ---------------------------------------------------------------------------

class TestAddExerciseSet:
    async def test_logs_sets_and_calculates_volume(self, patch_pool):
        # _resolve_exercise returns existing exercise
        patch_pool.fetchrow.return_value = row(id=FAKE_EXERCISE_ID, name="Supino Reto")
        patch_pool.execute.return_value = "INSERT"

        from src.agents.health_fitness.tools import add_exercise_set

        result = await add_exercise_set.ainvoke({
            "workout_id": FAKE_WORKOUT_ID,
            "exercise_name": "Supino Reto",
            "sets": [
                {"reps": 10, "weight_kg": 80, "rpe": 7},
                {"reps": 8, "weight_kg": 80, "rpe": 9},
            ],
        })

        assert "Supino Reto" in result
        assert "2" in result  # 2 sets logged
        # Volume: (10*80) + (8*80) = 1440
        assert "1440" in result
        assert patch_pool.execute.call_count == 2

    async def test_rejects_empty_sets(self, patch_pool):
        from src.agents.health_fitness.tools import add_exercise_set

        result = await add_exercise_set.ainvoke({
            "workout_id": FAKE_WORKOUT_ID,
            "exercise_name": "Supino Reto",
            "sets": [],
        })

        assert "ao menos 1" in result.lower() or "at least" in result.lower()
        patch_pool.execute.assert_not_called()

    async def test_creates_exercise_when_not_found(self, patch_pool):
        # First fetchrow returns None (not found), second returns the new exercise
        patch_pool.fetchrow.side_effect = [
            None,  # exercise lookup fails
            row(id=FAKE_EXERCISE_ID, name="Novo Exercício"),  # INSERT exercises
        ]
        patch_pool.execute.return_value = "INSERT"

        from src.agents.health_fitness.tools import add_exercise_set

        result = await add_exercise_set.ainvoke({
            "workout_id": FAKE_WORKOUT_ID,
            "exercise_name": "Novo Exercício",
            "sets": [{"reps": 12, "weight_kg": 40}],
        })

        assert "Novo Exercício" in result
        # 2 fetchrow calls: lookup + insert exercise
        assert patch_pool.fetchrow.call_count == 2


# ---------------------------------------------------------------------------
# get_workout_history
# ---------------------------------------------------------------------------

class TestGetWorkoutHistory:
    async def test_returns_formatted_history(self, patch_pool):
        started = datetime(2026, 2, 20, 7, 0, tzinfo=timezone.utc)
        w_id = uuid.uuid4()
        patch_pool.fetch.side_effect = [
            [row(id=w_id, title="Push A", workout_type="strength", started_at=started, duration_minutes=60)],
            [row(workout_id=w_id, reps=10, weight_kg=Decimal("80"), exercise_name="Supino Reto", muscle_group="chest")],
        ]

        from src.agents.health_fitness.tools import get_workout_history

        result = await get_workout_history.ainvoke({"days": 7})

        assert "1 sessões" in result or "1 sess" in result
        assert "Supino" in result
        assert "chest" in result

    async def test_returns_message_when_empty(self, patch_pool):
        patch_pool.fetch.side_effect = [
            [],  # workouts
        ]

        from src.agents.health_fitness.tools import get_workout_history

        result = await get_workout_history.ainvoke({"days": 7})

        assert "Nenhum" in result or "nenhum" in result


# ---------------------------------------------------------------------------
# log_body_measurement
# ---------------------------------------------------------------------------

class TestLogBodyMeasurement:
    async def test_inserts_measurement(self, patch_pool):
        measured = datetime(2026, 2, 22, 7, 0, tzinfo=timezone.utc)
        patch_pool.fetchrow.return_value = row(
            id=FAKE_MEASUREMENT_ID,
            weight_kg=Decimal("82.5"),
            body_fat_pct=Decimal("18.2"),
            measured_at=measured,
        )

        from src.agents.health_fitness.tools import log_body_measurement

        result = await log_body_measurement.ainvoke({
            "weight_kg": 82.5,
            "body_fat_pct": 18.2,
        })

        assert FAKE_MEASUREMENT_ID in result
        assert "82.5" in result
        assert "18.2" in result

    async def test_rejects_negative_weight(self, patch_pool):
        from src.agents.health_fitness.tools import log_body_measurement

        result = await log_body_measurement.ainvoke({"weight_kg": -5.0})

        assert "maior que 0" in result.lower() or "must be" in result.lower()
        patch_pool.fetchrow.assert_not_called()

    async def test_rejects_body_fat_out_of_range(self, patch_pool):
        from src.agents.health_fitness.tools import log_body_measurement

        result = await log_body_measurement.ainvoke({"body_fat_pct": 75.0})

        assert "1" in result and "70" in result
        patch_pool.fetchrow.assert_not_called()

    async def test_rejects_zero_weight(self, patch_pool):
        from src.agents.health_fitness.tools import log_body_measurement

        result = await log_body_measurement.ainvoke({"weight_kg": 0.0})

        assert "maior que 0" in result.lower()
        patch_pool.fetchrow.assert_not_called()


# ---------------------------------------------------------------------------
# get_body_progress
# ---------------------------------------------------------------------------

class TestGetBodyProgress:
    async def test_calculates_deltas(self, patch_pool):
        d1 = datetime(2026, 1, 22, 7, 0, tzinfo=timezone.utc)
        d2 = datetime(2026, 2, 22, 7, 0, tzinfo=timezone.utc)
        patch_pool.fetch.return_value = [
            row(weight_kg=Decimal("85.0"), body_fat_pct=Decimal("20.0"), muscle_mass_kg=Decimal("67.0"), measured_at=d1),
            row(weight_kg=Decimal("82.5"), body_fat_pct=Decimal("18.2"), muscle_mass_kg=Decimal("67.4"), measured_at=d2),
        ]

        from src.agents.health_fitness.tools import get_body_progress

        result = await get_body_progress.ainvoke({"days": 30})

        assert "82.5" in result  # current weight
        assert "85.0" in result  # start weight
        assert "-2.5" in result  # delta

    async def test_returns_message_when_no_data(self, patch_pool):
        patch_pool.fetch.return_value = []

        from src.agents.health_fitness.tools import get_body_progress

        result = await get_body_progress.ainvoke({"days": 30})

        assert "Nenhuma" in result or "nenhuma" in result


# ---------------------------------------------------------------------------
# log_meal
# ---------------------------------------------------------------------------

class TestLogMeal:
    async def test_inserts_meal(self, patch_pool):
        logged = datetime(2026, 2, 22, 13, 0, tzinfo=timezone.utc)
        patch_pool.fetchrow.return_value = row(
            id=FAKE_MEAL_ID, meal_type="lunch", logged_at=logged,
        )

        from src.agents.health_fitness.tools import log_meal

        result = await log_meal.ainvoke({
            "meal_type": "lunch",
            "description": "Arroz, feijão, frango",
            "calories": 650,
            "protein_g": 48.0,
        })

        assert FAKE_MEAL_ID in result
        assert "lunch" in result
        assert "650" in result
        assert "48" in result

    async def test_rejects_invalid_meal_type(self, patch_pool):
        from src.agents.health_fitness.tools import log_meal

        result = await log_meal.ainvoke({
            "meal_type": "brunch",
            "description": "Ovos",
        })

        assert "inválido" in result.lower() or "invalid" in result.lower()
        patch_pool.fetchrow.assert_not_called()


# ---------------------------------------------------------------------------
# get_nutrition_summary
# ---------------------------------------------------------------------------

class TestGetNutritionSummary:
    async def test_returns_averages(self, patch_pool):
        patch_pool.fetchrow.side_effect = [
            row(  # averages subquery
                days_logged=5,
                avg_calories=Decimal("2150"),
                avg_protein=Decimal("165"),
                avg_carbs=Decimal("220"),
                avg_fat=Decimal("72"),
            ),
            None,  # no active diet plan
        ]

        from src.agents.health_fitness.tools import get_nutrition_summary

        result = await get_nutrition_summary.ainvoke({"days": 7})

        assert "2150" in result
        assert "165" in result
        assert "5" in result  # days logged

    async def test_returns_message_when_no_data(self, patch_pool):
        patch_pool.fetchrow.side_effect = [
            row(days_logged=0, avg_calories=Decimal("0"), avg_protein=Decimal("0"),
                avg_carbs=Decimal("0"), avg_fat=Decimal("0")),
        ]

        from src.agents.health_fitness.tools import get_nutrition_summary

        result = await get_nutrition_summary.ainvoke({"days": 7})

        assert "Nenhuma" in result or "nenhuma" in result

    async def test_compares_with_active_plan(self, patch_pool):
        patch_pool.fetchrow.side_effect = [
            row(
                days_logged=6,
                avg_calories=Decimal("2150"),
                avg_protein=Decimal("165"),
                avg_carbs=Decimal("220"),
                avg_fat=Decimal("72"),
            ),
            row(  # active plan
                name="Cutting Fev",
                target_calories=2200,
                target_protein_g=180,
                target_carbs_g=220,
                target_fat_g=73,
            ),
        ]

        from src.agents.health_fitness.tools import get_nutrition_summary

        result = await get_nutrition_summary.ainvoke({"days": 7})

        assert "Cutting Fev" in result
        assert "Aderência" in result or "aderência" in result


# ---------------------------------------------------------------------------
# create_diet_plan
# ---------------------------------------------------------------------------

class TestCreateDietPlan:
    async def test_creates_plan_and_deactivates_previous(self, patch_pool):
        patch_pool.execute.return_value = "UPDATE 1"
        patch_pool.fetchrow.return_value = row(
            id=FAKE_PLAN_ID, name="Cutting Fev 2026", goal="cut", is_active=True,
        )

        from src.agents.health_fitness.tools import create_diet_plan

        result = await create_diet_plan.ainvoke({
            "name": "Cutting Fev 2026",
            "goal": "cut",
            "target_calories": 2200,
            "target_protein_g": 180,
            "target_carbs_g": 220,
            "target_fat_g": 73,
        })

        assert FAKE_PLAN_ID in result
        assert "Cutting Fev 2026" in result
        # Deactivate previous + INSERT
        patch_pool.execute.assert_called_once()
        patch_pool.fetchrow.assert_called_once()

    async def test_rejects_invalid_goal(self, patch_pool):
        from src.agents.health_fitness.tools import create_diet_plan

        result = await create_diet_plan.ainvoke({
            "name": "Plano X",
            "goal": "destroy",
            "target_calories": 2000,
            "target_protein_g": 150,
            "target_carbs_g": 200,
            "target_fat_g": 70,
        })

        assert "inválido" in result.lower() or "invalid" in result.lower()
        patch_pool.execute.assert_not_called()

    async def test_rejects_zero_calories(self, patch_pool):
        from src.agents.health_fitness.tools import create_diet_plan

        result = await create_diet_plan.ainvoke({
            "name": "Plano X",
            "goal": "cut",
            "target_calories": 0,
            "target_protein_g": 150,
            "target_carbs_g": 200,
            "target_fat_g": 70,
        })

        assert "maior que 0" in result.lower()
        patch_pool.execute.assert_not_called()


# ---------------------------------------------------------------------------
# suggest_workout
# ---------------------------------------------------------------------------

class TestSuggestWorkout:
    async def test_returns_suggestion(self, patch_pool):
        started = datetime(2026, 2, 20, 7, 0, tzinfo=timezone.utc)
        patch_pool.fetch.side_effect = [
            [  # last 7 days sets
                row(name="Supino Reto", muscle_group="chest", reps=10, weight_kg=Decimal("80"), started_at=started),
            ],
            [  # exercises for suggested group
                row(name="Puxada Frente", is_compound=True, equipment="cable"),
                row(name="Remada Curvada", is_compound=True, equipment="barbell"),
            ],
        ]

        from src.agents.health_fitness.tools import suggest_workout

        result = await suggest_workout.ainvoke({"duration_minutes": 60})

        assert "Puxada" in result or "Remada" in result
        # Should suggest a group other than chest (since chest was trained)

    async def test_suggests_specific_focus(self, patch_pool):
        patch_pool.fetch.side_effect = [
            [],  # no recent sets
            [  # exercises for chest
                row(name="Supino Reto", is_compound=True, equipment="barbell"),
                row(name="Crucifixo", is_compound=False, equipment="dumbbell"),
            ],
        ]

        from src.agents.health_fitness.tools import suggest_workout

        result = await suggest_workout.ainvoke({"focus": "chest", "duration_minutes": 45})

        assert "CHEST" in result
        assert "Supino" in result


# ---------------------------------------------------------------------------
# get_health_dashboard
# ---------------------------------------------------------------------------

class TestGetHealthDashboard:
    async def test_returns_combined_dashboard(self, patch_pool):
        started = datetime(2026, 2, 20, 7, 0, tzinfo=timezone.utc)
        measured = datetime(2026, 2, 22, 7, 0, tzinfo=timezone.utc)
        w_id = uuid.uuid4()

        patch_pool.fetch.side_effect = [
            [row(id=w_id, title="Push A", workout_type="strength", started_at=started, duration_minutes=60)],
            [row(muscle_group="chest", reps=10, weight_kg=Decimal("80"))],
        ]
        patch_pool.fetchrow.side_effect = [
            row(weight_kg=Decimal("82.5"), body_fat_pct=Decimal("18.2"), measured_at=measured),  # latest body
            row(weight_kg=Decimal("83.0")),  # prev body
            row(days_logged=5, avg_calories=Decimal("2100"), avg_protein=Decimal("160")),  # nutrition avg
            row(target_calories=2200),  # diet plan
        ]

        from src.agents.health_fitness.tools import get_health_dashboard

        result = await get_health_dashboard.ainvoke({"days": 7})

        assert "Dashboard" in result or "dashboard" in result
        assert "82.5" in result  # weight
        assert "chest" in result  # muscle group
        assert "2100" in result  # avg calories
