"""Health & Fitness agent tools — workouts, body measurements, nutrition, diet plans."""
from __future__ import annotations

import json
import logging
from decimal import Decimal

from langchain_core.tools import tool

from src.shared.database import get_pool
from src.shared.tools import parse_datetime, safe_tool_call

logger = logging.getLogger(__name__)

DEFAULT_USER_ID = "00000000-0000-0000-0000-000000000001"

VALID_WORKOUT_TYPES = ("strength", "cardio", "flexibility", "mixed")
VALID_MEAL_TYPES = ("breakfast", "lunch", "dinner", "snack", "pre_workout", "post_workout")
VALID_DIET_GOALS = ("cut", "bulk", "maintain", "recomp")


def _dec(v: Decimal | None) -> float | None:
    """Convert Decimal to float for display, preserving None."""
    return float(v) if v is not None else None


async def _resolve_exercise(pool, name: str) -> tuple[str, str]:
    """Find exercise by name (ILIKE) or create it. Returns (exercise_id, canonical_name)."""
    row = await pool.fetchrow(
        "SELECT id, name FROM exercises WHERE name ILIKE $1", name
    )
    if row:
        return str(row["id"]), row["name"]
    new = await pool.fetchrow(
        """
        INSERT INTO exercises (name, muscle_group, is_compound)
        VALUES ($1, 'other', FALSE)
        RETURNING id, name
        """,
        name,
    )
    return str(new["id"]), new["name"]


# =============================================================================
# Workouts
# =============================================================================

@tool
@safe_tool_call
async def log_workout(
    workout_type: str,
    title: str | None = None,
    started_at: str | None = None,
    duration_minutes: int | None = None,
    notes: str | None = None,
) -> str:
    """Start a workout session. Call this before add_exercise_set to create the session.

    Args:
        workout_type: Type of workout — strength, cardio, flexibility or mixed.
        title: Optional name for the session. E.g. 'Push A — Peito e Tríceps'.
        started_at: ISO 8601 datetime. Defaults to now.
        duration_minutes: Total duration in minutes, if known.
        notes: General observations about the session.
    """
    if workout_type not in VALID_WORKOUT_TYPES:
        return f"Tipo inválido: '{workout_type}'. Use: {', '.join(VALID_WORKOUT_TYPES)}"

    pool = get_pool()
    row = await pool.fetchrow(
        """
        INSERT INTO workouts (user_id, title, workout_type, started_at, duration_minutes, notes)
        VALUES ($1, $2, $3, COALESCE($4::timestamptz, NOW()), $5, $6)
        RETURNING id, title, workout_type, started_at
        """,
        DEFAULT_USER_ID,
        title,
        workout_type,
        parse_datetime(started_at),
        duration_minutes,
        notes,
    )
    return (
        f"Treino criado (ID: {row['id']})\n"
        f"  Tipo: {row['workout_type']}\n"
        f"  Título: {row['title'] or '(sem título)'}\n"
        f"  Início: {row['started_at']}"
    )


@tool
@safe_tool_call
async def add_exercise_set(
    workout_id: str,
    exercise_name: str,
    sets: list[dict],
    duration_seconds: int | None = None,
    distance_meters: float | None = None,
) -> str:
    """Log one or more sets of an exercise within a workout session.

    Always ask about RPE if the user didn't mention it — it's valuable for detecting
    overtraining. For cardio, use duration_seconds and distance_meters instead of
    reps and weight_kg.

    Args:
        workout_id: UUID of the session returned by log_workout.
        exercise_name: Exercise name. E.g. 'Supino Reto'. Looked up in the exercises catalog.
        sets: List of sets. Each item: {reps, weight_kg, rpe, notes}. At least 1 required.
        duration_seconds: For cardio or isometric exercises (plank, etc.).
        distance_meters: For running, cycling, rowing.
    """
    if not sets:
        return "Erro: 'sets' deve conter ao menos 1 série."

    pool = get_pool()
    exercise_id, canonical_name = await _resolve_exercise(pool, exercise_name)

    total_volume = 0.0
    logged: list[str] = []

    for i, s in enumerate(sets, start=1):
        reps = s.get("reps")
        weight_kg = s.get("weight_kg")
        rpe = s.get("rpe")
        set_notes = s.get("notes")

        await pool.execute(
            """
            INSERT INTO workout_sets
                (workout_id, exercise_id, set_number, reps, weight_kg,
                 duration_seconds, distance_meters, rpe, notes)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
            """,
            workout_id,
            exercise_id,
            i,
            reps,
            weight_kg,
            duration_seconds,
            distance_meters,
            rpe,
            set_notes,
        )
        vol = (reps or 0) * (weight_kg or 0)
        total_volume += vol
        parts = []
        if reps is not None:
            parts.append(f"{reps} reps")
        if weight_kg is not None:
            parts.append(f"{weight_kg}kg")
        if rpe is not None:
            parts.append(f"RPE {rpe}")
        logged.append(f"  Série {i}: {' × '.join(parts) if parts else 'registrada'}")

    lines = [
        f"Exercício: {canonical_name}",
        f"Séries registradas: {len(sets)}",
        f"Volume total: {total_volume:.0f} kg",
        *logged,
    ]
    return "\n".join(lines)


@tool
@safe_tool_call
async def get_workout_history(
    days: int = 30,
    workout_type: str | None = None,
    exercise_name: str | None = None,
    muscle_group: str | None = None,
) -> str:
    """Return workout history with optional filters. Use for progress analysis,
    suggesting workouts based on recent frequency, or detecting neglected muscle groups.

    Args:
        days: Look-back window in days. Defaults to 30.
        workout_type: Filter by type: strength, cardio, flexibility, mixed.
        exercise_name: Filter by a specific exercise name.
        muscle_group: Filter by muscle group: chest, back, legs, shoulders, arms, core, cardio.
    """
    pool = get_pool()

    workouts = await pool.fetch(
        """
        SELECT w.id, w.title, w.workout_type, w.started_at, w.duration_minutes
        FROM workouts w
        WHERE w.user_id = $1
          AND w.started_at >= NOW() - ($2 || ' days')::interval
        ORDER BY w.started_at DESC
        """,
        DEFAULT_USER_ID,
        str(days),
    )

    if workout_type:
        workouts = [w for w in workouts if w["workout_type"] == workout_type]

    if not workouts:
        return f"Nenhum treino encontrado nos últimos {days} dias."

    workout_ids = [w["id"] for w in workouts]

    sets_rows = await pool.fetch(
        """
        SELECT ws.workout_id, ws.reps, ws.weight_kg, e.name AS exercise_name,
               e.muscle_group
        FROM workout_sets ws
        JOIN exercises e ON ws.exercise_id = e.id
        WHERE ws.workout_id = ANY($1)
        """,
        workout_ids,
    )

    # Filter by exercise/muscle_group if needed
    if exercise_name:
        sets_rows = [s for s in sets_rows if exercise_name.lower() in s["exercise_name"].lower()]
    if muscle_group:
        sets_rows = [s for s in sets_rows if s["muscle_group"] == muscle_group]

    # Aggregate volume by muscle group
    volume_by_muscle: dict[str, dict] = {}
    sets_by_workout: dict[str, list[str]] = {}
    vol_by_workout: dict[str, float] = {}

    for s in sets_rows:
        wid = str(s["workout_id"])
        mg = s["muscle_group"]
        reps = s["reps"] or 0
        weight = float(s["weight_kg"] or 0)
        vol = reps * weight

        if mg not in volume_by_muscle:
            volume_by_muscle[mg] = {"sets": 0, "volume_kg": 0.0}
        volume_by_muscle[mg]["sets"] += 1
        volume_by_muscle[mg]["volume_kg"] += vol

        if wid not in sets_by_workout:
            sets_by_workout[wid] = []
        if s["exercise_name"] not in sets_by_workout[wid]:
            sets_by_workout[wid].append(s["exercise_name"])

        vol_by_workout[wid] = vol_by_workout.get(wid, 0) + vol

    # Filter workouts that have matching sets (when exercise/muscle filter active)
    if exercise_name or muscle_group:
        matching_ids = {s["workout_id"] for s in sets_rows}
        workouts = [w for w in workouts if w["id"] in matching_ids]

    lines = [f"Histórico de treinos ({days} dias) — {len(workouts)} sessões\n"]

    for w in workouts[:10]:
        wid = str(w["id"])
        exercises = sets_by_workout.get(wid, [])
        vol = vol_by_workout.get(wid, 0)
        dt = w["started_at"].strftime("%Y-%m-%d") if w["started_at"] else "?"
        dur = f" ({w['duration_minutes']}min)" if w["duration_minutes"] else ""
        lines.append(
            f"• {dt}{dur} — {w['title'] or w['workout_type']}\n"
            f"  Exercícios: {', '.join(exercises) if exercises else '(sem séries)'}\n"
            f"  Volume: {vol:.0f} kg"
        )

    if volume_by_muscle:
        lines.append("\nVolume por grupo muscular:")
        for mg, data in sorted(volume_by_muscle.items()):
            lines.append(f"  • {mg}: {data['sets']} séries, {data['volume_kg']:.0f} kg")

    return "\n".join(lines)


# =============================================================================
# Body Measurements
# =============================================================================

@tool
@safe_tool_call
async def log_body_measurement(
    weight_kg: float | None = None,
    body_fat_pct: float | None = None,
    muscle_mass_kg: float | None = None,
    chest_cm: float | None = None,
    waist_cm: float | None = None,
    hip_cm: float | None = None,
    arm_cm: float | None = None,
    thigh_cm: float | None = None,
    measured_at: str | None = None,
    notes: str | None = None,
) -> str:
    """Record body measurements. All fields are optional — log only what the user reported.
    Never estimate or calculate values not explicitly given.

    Args:
        weight_kg: Weight in kg.
        body_fat_pct: Body fat percentage.
        muscle_mass_kg: Muscle mass in kg (bioimpedance).
        chest_cm: Chest circumference in cm.
        waist_cm: Waist circumference in cm.
        hip_cm: Hip circumference in cm.
        arm_cm: Arm (biceps) circumference in cm.
        thigh_cm: Thigh circumference in cm.
        measured_at: ISO 8601 datetime. Defaults to now.
        notes: Context: fasting, after workout, morning, etc.
    """
    if weight_kg is not None and weight_kg <= 0:
        return "Erro: weight_kg deve ser maior que 0."
    if body_fat_pct is not None and not (1 <= body_fat_pct <= 70):
        return "Erro: body_fat_pct deve estar entre 1 e 70."

    pool = get_pool()
    row = await pool.fetchrow(
        """
        INSERT INTO body_measurements
            (user_id, weight_kg, body_fat_pct, muscle_mass_kg,
             chest_cm, waist_cm, hip_cm, arm_cm, thigh_cm,
             measured_at, notes)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9,
                COALESCE($10::timestamptz, NOW()), $11)
        RETURNING id, weight_kg, body_fat_pct, measured_at
        """,
        DEFAULT_USER_ID,
        weight_kg,
        body_fat_pct,
        muscle_mass_kg,
        chest_cm,
        waist_cm,
        hip_cm,
        arm_cm,
        thigh_cm,
        parse_datetime(measured_at),
        notes,
    )
    parts = [f"Medida registrada (ID: {row['id']})"]
    if row["weight_kg"] is not None:
        parts.append(f"Peso: {_dec(row['weight_kg'])} kg")
    if row["body_fat_pct"] is not None:
        parts.append(f"Gordura: {_dec(row['body_fat_pct'])}%")
    return " | ".join(parts)


@tool
@safe_tool_call
async def get_body_progress(days: int = 30) -> str:
    """Return body measurement evolution over time, with deltas calculated for the period.
    Use to answer about weight, body fat and body composition progress.

    Args:
        days: Analysis window in days. Defaults to 30.
    """
    pool = get_pool()
    rows = await pool.fetch(
        """
        SELECT weight_kg, body_fat_pct, muscle_mass_kg, measured_at
        FROM body_measurements
        WHERE user_id = $1
          AND measured_at >= NOW() - ($2 || ' days')::interval
        ORDER BY measured_at ASC
        """,
        DEFAULT_USER_ID,
        str(days),
    )
    if not rows:
        return f"Nenhuma medida registrada nos últimos {days} dias."

    start = rows[0]
    current = rows[-1]

    lines = [f"Progresso corporal ({days} dias) — {len(rows)} medições\n"]

    # Current values
    cur_parts = []
    if current["weight_kg"] is not None:
        cur_parts.append(f"Peso: {_dec(current['weight_kg'])} kg")
    if current["body_fat_pct"] is not None:
        cur_parts.append(f"Gordura: {_dec(current['body_fat_pct'])}%")
    if current["muscle_mass_kg"] is not None:
        cur_parts.append(f"Massa muscular: {_dec(current['muscle_mass_kg'])} kg")
    if cur_parts:
        lines.append(f"Atual ({current['measured_at'].strftime('%Y-%m-%d')}): {' | '.join(cur_parts)}")

    # Start values
    start_parts = []
    if start["weight_kg"] is not None:
        start_parts.append(f"Peso: {_dec(start['weight_kg'])} kg")
    if start["body_fat_pct"] is not None:
        start_parts.append(f"Gordura: {_dec(start['body_fat_pct'])}%")
    if start["muscle_mass_kg"] is not None:
        start_parts.append(f"Massa muscular: {_dec(start['muscle_mass_kg'])} kg")
    if start_parts:
        lines.append(f"Início ({start['measured_at'].strftime('%Y-%m-%d')}): {' | '.join(start_parts)}")

    # Deltas
    deltas = []
    if start["weight_kg"] is not None and current["weight_kg"] is not None:
        d = float(current["weight_kg"] - start["weight_kg"])
        sign = "+" if d > 0 else ""
        deltas.append(f"Peso: {sign}{d:.1f} kg")
        # Weekly rate
        weeks = max(days / 7, 1)
        rate = d / weeks
        deltas.append(f"Taxa semanal: {sign}{rate:.2f} kg/sem")
    if start["body_fat_pct"] is not None and current["body_fat_pct"] is not None:
        d = float(current["body_fat_pct"] - start["body_fat_pct"])
        sign = "+" if d > 0 else ""
        deltas.append(f"Gordura: {sign}{d:.1f}%")
    if start["muscle_mass_kg"] is not None and current["muscle_mass_kg"] is not None:
        d = float(current["muscle_mass_kg"] - start["muscle_mass_kg"])
        sign = "+" if d > 0 else ""
        deltas.append(f"Massa muscular: {sign}{d:.1f} kg")

    if deltas:
        lines.append(f"\nVariação: {' | '.join(deltas)}")

    return "\n".join(lines)


# =============================================================================
# Nutrition
# =============================================================================

@tool
@safe_tool_call
async def log_meal(
    meal_type: str,
    description: str | None = None,
    calories: int | None = None,
    protein_g: float | None = None,
    carbs_g: float | None = None,
    fat_g: float | None = None,
    logged_at: str | None = None,
) -> str:
    """Record a meal. Macro fields are optional — the user may log just the description.
    Never estimate calories or macros unless the user provides them explicitly.

    Args:
        meal_type: breakfast, lunch, dinner, snack, pre_workout or post_workout.
        description: What was consumed.
        calories: Total calories in kcal.
        protein_g: Protein in grams.
        carbs_g: Carbohydrates in grams.
        fat_g: Fat in grams.
        logged_at: ISO 8601 datetime. Defaults to now.
    """
    if meal_type not in VALID_MEAL_TYPES:
        return f"Tipo de refeição inválido: '{meal_type}'. Use: {', '.join(VALID_MEAL_TYPES)}"

    pool = get_pool()
    row = await pool.fetchrow(
        """
        INSERT INTO nutrition_logs
            (user_id, meal_type, description, calories, protein_g, carbs_g, fat_g,
             logged_at)
        VALUES ($1, $2, $3, $4, $5, $6, $7,
                COALESCE($8::timestamptz, NOW()))
        RETURNING id, meal_type, logged_at
        """,
        DEFAULT_USER_ID,
        meal_type,
        description,
        calories,
        protein_g,
        carbs_g,
        fat_g,
        parse_datetime(logged_at),
    )
    parts = [f"Refeição registrada ({row['meal_type']}) — ID: {row['id']}"]
    if description:
        parts.append(f"Descrição: {description}")
    if calories is not None:
        parts.append(f"{calories} kcal")
    if protein_g is not None:
        parts.append(f"{protein_g}g proteína")
    return " | ".join(parts)


@tool
@safe_tool_call
async def get_nutrition_summary(days: int = 7) -> str:
    """Return macro and calorie intake summary for a period. Compares with the active
    diet plan if one exists. Use to answer about diet adherence and caloric balance.

    Args:
        days: Analysis window in days. Defaults to 7.
    """
    pool = get_pool()

    # Daily averages
    avg_row = await pool.fetchrow(
        """
        SELECT
            COUNT(DISTINCT DATE(logged_at)) AS days_logged,
            COALESCE(AVG(daily_cal), 0)     AS avg_calories,
            COALESCE(AVG(daily_prot), 0)    AS avg_protein,
            COALESCE(AVG(daily_carb), 0)    AS avg_carbs,
            COALESCE(AVG(daily_fat), 0)     AS avg_fat
        FROM (
            SELECT DATE(logged_at) AS d,
                   SUM(calories)   AS daily_cal,
                   SUM(protein_g)  AS daily_prot,
                   SUM(carbs_g)    AS daily_carb,
                   SUM(fat_g)      AS daily_fat
            FROM nutrition_logs
            WHERE user_id = $1
              AND logged_at >= NOW() - ($2 || ' days')::interval
            GROUP BY DATE(logged_at)
        ) sub
        """,
        DEFAULT_USER_ID,
        str(days),
    )

    days_logged = avg_row["days_logged"] if avg_row else 0
    if days_logged == 0:
        return f"Nenhuma refeição registrada nos últimos {days} dias."

    lines = [
        f"Resumo nutricional ({days} dias) — {days_logged} dias registrados\n",
        "Médias diárias:",
        f"  Calorias: {_dec(avg_row['avg_calories']):.0f} kcal",
        f"  Proteína: {_dec(avg_row['avg_protein']):.0f} g",
        f"  Carboidratos: {_dec(avg_row['avg_carbs']):.0f} g",
        f"  Gordura: {_dec(avg_row['avg_fat']):.0f} g",
    ]

    # Compare with active diet plan
    plan = await pool.fetchrow(
        """
        SELECT name, target_calories, target_protein_g, target_carbs_g, target_fat_g
        FROM diet_plans
        WHERE user_id = $1 AND is_active = TRUE
        """,
        DEFAULT_USER_ID,
    )
    if plan:
        cal_adh = (_dec(avg_row["avg_calories"]) / plan["target_calories"] * 100) if plan["target_calories"] else 0
        prot_adh = (_dec(avg_row["avg_protein"]) / plan["target_protein_g"] * 100) if plan["target_protein_g"] else 0
        lines.append(
            f"\nPlano ativo: {plan['name']}\n"
            f"  Meta: {plan['target_calories']} kcal | "
            f"{plan['target_protein_g']}g prot | "
            f"{plan['target_carbs_g']}g carb | "
            f"{plan['target_fat_g']}g gord\n"
            f"  Aderência: calorias {cal_adh:.0f}% | proteína {prot_adh:.0f}%"
        )

    days_missing = days - days_logged
    if days_missing > 0:
        lines.append(f"\nDias sem registro: {days_missing}")

    return "\n".join(lines)


@tool
@safe_tool_call
async def create_diet_plan(
    name: str,
    goal: str,
    target_calories: int,
    target_protein_g: int,
    target_carbs_g: int,
    target_fat_g: int,
    notes: str | None = None,
) -> str:
    """Create a diet plan with daily macro targets. Use only after collecting the user's
    goal, current weight, activity level and dietary restrictions. Use interrupt() before
    creating to confirm the calculated targets.

    Args:
        name: Plan name. E.g. 'Cutting Fevereiro 2026'.
        goal: cut, bulk, maintain or recomp.
        target_calories: Daily calorie target in kcal. Must be > 0.
        target_protein_g: Daily protein target in grams.
        target_carbs_g: Daily carbohydrate target in grams.
        target_fat_g: Daily fat target in grams.
        notes: Restrictions, preferences and plan notes.
    """
    if goal not in VALID_DIET_GOALS:
        return f"Objetivo inválido: '{goal}'. Use: {', '.join(VALID_DIET_GOALS)}"
    if target_calories <= 0:
        return "Erro: target_calories deve ser maior que 0."

    pool = get_pool()

    # Deactivate previous active plan
    await pool.execute(
        """
        UPDATE diet_plans
        SET is_active = FALSE, updated_at = NOW()
        WHERE user_id = $1 AND is_active = TRUE
        """,
        DEFAULT_USER_ID,
    )

    row = await pool.fetchrow(
        """
        INSERT INTO diet_plans
            (user_id, name, goal, target_calories, target_protein_g,
             target_carbs_g, target_fat_g, notes)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
        RETURNING id, name, goal, is_active
        """,
        DEFAULT_USER_ID,
        name,
        goal,
        target_calories,
        target_protein_g,
        target_carbs_g,
        target_fat_g,
        notes,
    )
    return (
        f"Plano de dieta criado: '{row['name']}' (ID: {row['id']})\n"
        f"  Objetivo: {row['goal']}\n"
        f"  Calorias: {target_calories} kcal\n"
        f"  Proteína: {target_protein_g}g | Carbs: {target_carbs_g}g | Gordura: {target_fat_g}g\n"
        f"  Ativo: {'sim' if row['is_active'] else 'não'}"
    )


# =============================================================================
# Analysis / Suggestions
# =============================================================================

@tool
@safe_tool_call
async def suggest_workout(
    focus: str | None = None,
    duration_minutes: int = 60,
    equipment: str = "gym",
) -> str:
    """Suggest a workout based on the user's recent history, prioritizing muscle groups
    that are lagging or have lower volume this week. Takes into account available time
    and the user's current goal.

    Args:
        focus: Target muscle group. E.g. chest, back, legs. Default: agent decides.
        duration_minutes: Available time in minutes. Defaults to 60.
        equipment: gym, home or bodyweight. Defaults to gym.
    """
    pool = get_pool()

    # Get last 7 days of sets with muscle groups
    sets_rows = await pool.fetch(
        """
        SELECT e.name, e.muscle_group, ws.reps, ws.weight_kg, w.started_at
        FROM workout_sets ws
        JOIN exercises e ON ws.exercise_id = e.id
        JOIN workouts w ON ws.workout_id = w.id
        WHERE w.user_id = $1
          AND w.started_at >= NOW() - '7 days'::interval
        ORDER BY w.started_at DESC
        """,
        DEFAULT_USER_ID,
    )

    # Count sets per muscle group
    sets_per_muscle: dict[str, int] = {}
    last_trained: dict[str, str] = {}
    last_weights: dict[str, float] = {}

    for s in sets_rows:
        mg = s["muscle_group"]
        sets_per_muscle[mg] = sets_per_muscle.get(mg, 0) + 1
        if mg not in last_trained:
            last_trained[mg] = s["started_at"].strftime("%Y-%m-%d")
        if s["weight_kg"] and s["name"] not in last_weights:
            last_weights[s["name"]] = float(s["weight_kg"])

    # Determine focus if not specified
    all_groups = ["chest", "back", "legs", "shoulders", "arms", "core"]
    if not focus:
        # Pick the group with fewest sets (or not trained at all)
        untrained = [g for g in all_groups if g not in sets_per_muscle]
        if untrained:
            focus = untrained[0]
        else:
            focus = min(sets_per_muscle, key=sets_per_muscle.get)

    weekly_sets = sets_per_muscle.get(focus, 0)

    # Fetch exercises for the focus group
    exercises = await pool.fetch(
        """
        SELECT name, is_compound, equipment
        FROM exercises
        WHERE muscle_group = $1
        ORDER BY is_compound DESC, name ASC
        """,
        focus,
    )

    if equipment != "gym":
        exercises = [e for e in exercises if e["equipment"] in (equipment, "bodyweight", None)]

    if not exercises:
        return f"Nenhum exercício encontrado para '{focus}' com equipamento '{equipment}'."

    # Build suggestion (limit exercises by time)
    max_exercises = max(2, duration_minutes // 15)
    selected = exercises[:max_exercises]

    lines = [
        f"Sugestão de treino: {focus.upper()}",
        f"Volume semanal atual ({focus}): {weekly_sets} séries",
    ]

    if weekly_sets >= 14:
        lines.append(f"⚠️ Volume alto ({weekly_sets} séries) — considere descanso ou outro grupo")

    last = last_trained.get(focus)
    if last:
        lines.append(f"Último treino de {focus}: {last}")
    else:
        lines.append(f"Sem treino de {focus} nos últimos 7 dias")

    lines.append(f"\nExercícios sugeridos ({duration_minutes}min):")
    for ex in selected:
        last_w = last_weights.get(ex["name"])
        weight_hint = f" (última carga: {last_w:.0f}kg)" if last_w else ""
        sets_suggestion = "4 × 8-10" if ex["is_compound"] else "3 × 10-12"
        lines.append(f"  • {ex['name']} — {sets_suggestion}{weight_hint}")

    est_duration = len(selected) * 12
    lines.append(f"\nDuração estimada: ~{est_duration} min")

    return "\n".join(lines)


@tool
@safe_tool_call
async def get_health_dashboard(days: int = 7) -> str:
    """Return a complete health & fitness overview: recent workouts, volume by muscle
    group, body progress and diet adherence. Use for weekly reviews and when the user
    asks for a general overview.

    Args:
        days: Analysis window in days. Defaults to 7.
    """
    pool = get_pool()

    # --- Workouts section ---
    workouts = await pool.fetch(
        """
        SELECT id, title, workout_type, started_at, duration_minutes
        FROM workouts
        WHERE user_id = $1
          AND started_at >= NOW() - ($2 || ' days')::interval
        ORDER BY started_at DESC
        """,
        DEFAULT_USER_ID,
        str(days),
    )

    workout_ids = [w["id"] for w in workouts]
    sets_rows = []
    if workout_ids:
        sets_rows = await pool.fetch(
            """
            SELECT e.muscle_group, ws.reps, ws.weight_kg
            FROM workout_sets ws
            JOIN exercises e ON ws.exercise_id = e.id
            WHERE ws.workout_id = ANY($1)
            """,
            workout_ids,
        )

    volume_by_muscle: dict[str, int] = {}
    total_volume = 0.0
    for s in sets_rows:
        mg = s["muscle_group"]
        volume_by_muscle[mg] = volume_by_muscle.get(mg, 0) + 1
        total_volume += (s["reps"] or 0) * float(s["weight_kg"] or 0)

    # Overtraining alerts
    alerts = []
    for mg, count in volume_by_muscle.items():
        if count > 14:
            alerts.append(f"  ⚠️ {mg}: {count} séries — acima do limite recomendado de 14/semana")

    # --- Body section ---
    latest_body = await pool.fetchrow(
        """
        SELECT weight_kg, body_fat_pct, measured_at
        FROM body_measurements
        WHERE user_id = $1
        ORDER BY measured_at DESC
        LIMIT 1
        """,
        DEFAULT_USER_ID,
    )

    prev_body = await pool.fetchrow(
        """
        SELECT weight_kg
        FROM body_measurements
        WHERE user_id = $1
          AND measured_at >= NOW() - ($2 || ' days')::interval
        ORDER BY measured_at ASC
        LIMIT 1
        """,
        DEFAULT_USER_ID,
        str(days),
    )

    # --- Nutrition section ---
    nutrition = await pool.fetchrow(
        """
        SELECT
            COUNT(DISTINCT DATE(logged_at)) AS days_logged,
            COALESCE(AVG(daily_cal), 0)     AS avg_calories,
            COALESCE(AVG(daily_prot), 0)    AS avg_protein
        FROM (
            SELECT DATE(logged_at) AS d,
                   SUM(calories)   AS daily_cal,
                   SUM(protein_g)  AS daily_prot
            FROM nutrition_logs
            WHERE user_id = $1
              AND logged_at >= NOW() - ($2 || ' days')::interval
            GROUP BY DATE(logged_at)
        ) sub
        """,
        DEFAULT_USER_ID,
        str(days),
    )

    plan = await pool.fetchrow(
        "SELECT target_calories FROM diet_plans WHERE user_id = $1 AND is_active = TRUE",
        DEFAULT_USER_ID,
    )

    # --- Build dashboard ---
    sections: list[str] = [f"Dashboard de Saúde & Fitness ({days} dias)\n"]

    # Workouts
    sections.append(f"Treinos: {len(workouts)} sessões | Volume total: {total_volume:.0f} kg")
    if volume_by_muscle:
        muscle_line = " | ".join(f"{mg}: {c}s" for mg, c in sorted(volume_by_muscle.items()))
        sections.append(f"  Séries por grupo: {muscle_line}")
    if alerts:
        sections.append("  Alertas:\n" + "\n".join(alerts))

    # Body
    if latest_body and latest_body["weight_kg"] is not None:
        body_line = f"\nCorpo: {_dec(latest_body['weight_kg'])} kg"
        if latest_body["body_fat_pct"] is not None:
            body_line += f" | {_dec(latest_body['body_fat_pct'])}% gordura"
        if prev_body and prev_body["weight_kg"] is not None:
            delta = float(latest_body["weight_kg"] - prev_body["weight_kg"])
            sign = "+" if delta > 0 else ""
            body_line += f" | Variação: {sign}{delta:.1f} kg"
        sections.append(body_line)
    else:
        sections.append("\nCorpo: sem medidas registradas")

    # Nutrition
    days_logged = nutrition["days_logged"] if nutrition else 0
    if days_logged > 0:
        nut_line = (
            f"\nNutrição ({days_logged} dias registrados): "
            f"{_dec(nutrition['avg_calories']):.0f} kcal/dia | "
            f"{_dec(nutrition['avg_protein']):.0f}g proteína/dia"
        )
        if plan and plan["target_calories"]:
            adh = _dec(nutrition["avg_calories"]) / plan["target_calories"] * 100
            nut_line += f" | Aderência: {adh:.0f}%"
        sections.append(nut_line)
    else:
        sections.append(f"\nNutrição: sem registros nos últimos {days} dias")

    return "\n".join(sections)
