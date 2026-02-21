-- =============================================================================
-- Migration 003 — Health & Fitness Tables
-- =============================================================================
-- Tabelas do agente Health & Fitness: exercícios (referência global), treinos,
-- séries, medidas corporais, logs de nutrição e planos alimentares.
-- Depende de: 001_core_tables.sql (users)
-- =============================================================================

-- =============================================================================
-- exercises
-- =============================================================================
-- Catálogo global de exercícios — não é user-specific. Populado com seed de
-- exercícios comuns e expandido conforme o usuário registra novos movimentos.
-- Serve como referência para workout_sets evitar digitação livre inconsistente.
-- =============================================================================
CREATE TABLE IF NOT EXISTS exercises (
    id           UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    name         VARCHAR(128) NOT NULL,
    muscle_group VARCHAR(64)  NOT NULL,
    equipment    VARCHAR(64),
    description  TEXT,
    is_compound  BOOLEAN      NOT NULL DEFAULT FALSE,
    created_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT exercises_name_key UNIQUE (name)
);

CREATE INDEX IF NOT EXISTS idx_exercises_muscle_group ON exercises (muscle_group);

COMMENT ON TABLE  exercises              IS 'Catálogo global de exercícios — referência compartilhada, não user-specific.';
COMMENT ON COLUMN exercises.muscle_group IS 'Grupo muscular principal: chest, back, shoulders, arms, legs, core, full_body, cardio.';
COMMENT ON COLUMN exercises.equipment    IS 'Equipamento necessário: barbell, dumbbell, machine, cable, bodyweight, NULL = livre.';
COMMENT ON COLUMN exercises.is_compound  IS 'TRUE para movimentos multi-articulares (Supino, Agachamento, Levantamento Terra).';

-- Seed: exercícios mais comuns (idempotente — seguro re-executar)
INSERT INTO exercises (name, muscle_group, equipment, is_compound) VALUES
    ('Supino Reto',           'chest',     'barbell',    TRUE),
    ('Supino Inclinado',      'chest',     'barbell',    TRUE),
    ('Crucifixo',             'chest',     'dumbbell',   FALSE),
    ('Puxada Frente',         'back',      'cable',      TRUE),
    ('Remada Curvada',        'back',      'barbell',    TRUE),
    ('Levantamento Terra',    'back',      'barbell',    TRUE),
    ('Desenvolvimento',       'shoulders', 'barbell',    TRUE),
    ('Elevação Lateral',      'shoulders', 'dumbbell',   FALSE),
    ('Rosca Direta',          'arms',      'barbell',    FALSE),
    ('Tríceps Pulley',        'arms',      'cable',      FALSE),
    ('Agachamento Livre',     'legs',      'barbell',    TRUE),
    ('Leg Press',             'legs',      'machine',    TRUE),
    ('Cadeira Extensora',     'legs',      'machine',    FALSE),
    ('Stiff',                 'legs',      'barbell',    TRUE),
    ('Panturrilha em Pé',     'legs',      'machine',    FALSE),
    ('Prancha',               'core',      'bodyweight', FALSE),
    ('Abdominal Crunch',      'core',      'bodyweight', FALSE),
    ('Corrida',               'cardio',    NULL,         TRUE),
    ('Bicicleta Ergométrica', 'cardio',    'machine',    FALSE),
    ('Pular Corda',           'cardio',    NULL,         FALSE)
ON CONFLICT (name) DO NOTHING;

-- =============================================================================
-- workouts
-- =============================================================================
-- Sessão de treino do usuário. completed_at NULL indica treino em andamento.
-- duration_minutes pode ser calculado pela aplicação a partir de
-- (completed_at - started_at) ou preenchido manualmente pelo agente.
-- =============================================================================
CREATE TABLE IF NOT EXISTS workouts (
    id               UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          UUID        NOT NULL,
    title            VARCHAR(256),
    workout_type     VARCHAR(32) NOT NULL DEFAULT 'strength',
    duration_minutes INTEGER,
    notes            TEXT,
    started_at       TIMESTAMPTZ NOT NULL,
    completed_at     TIMESTAMPTZ,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT workouts_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT workouts_workout_type_check
        CHECK (workout_type IN ('strength', 'cardio', 'flexibility', 'mixed')),
    CONSTRAINT workouts_completed_after_started_check
        CHECK (completed_at IS NULL OR completed_at >= started_at)
);

CREATE INDEX IF NOT EXISTS idx_workouts_user_id ON workouts (user_id, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_workouts_type    ON workouts (user_id, workout_type);

COMMENT ON TABLE  workouts                  IS 'Sessão de treino do usuário. completed_at NULL = treino em andamento.';
COMMENT ON COLUMN workouts.title            IS 'Ex: "Peito e Tríceps — Push A", "Cardio HIIT". NULL = treino sem nome.';
COMMENT ON COLUMN workouts.workout_type     IS 'Tipo principal do treino: strength, cardio, flexibility, mixed.';
COMMENT ON COLUMN workouts.duration_minutes IS 'Duração total em minutos. Pode ser calculada de completed_at - started_at ou inserida manualmente.';

-- =============================================================================
-- workout_sets
-- =============================================================================
-- Séries individuais de um treino. Suporta tanto treinos de força (reps +
-- weight_kg) quanto cardio (duration_seconds + distance_meters). Campos
-- nullable permitem registrar qualquer modalidade sem colunas irrelevantes.
-- rpe (Rate of Perceived Exertion) é subjetivo — 1 (muito fácil) a 10 (máximo).
--
-- ON DELETE RESTRICT em exercise_id: impede deleção de exercícios que possuem
-- histórico de séries. Exercícios devem ser soft-deleted (is_active = FALSE)
-- para preservar o histórico de treinos.
-- =============================================================================
CREATE TABLE IF NOT EXISTS workout_sets (
    id               UUID           PRIMARY KEY DEFAULT gen_random_uuid(),
    workout_id       UUID           NOT NULL,
    exercise_id      UUID           NOT NULL,
    set_number       INTEGER        NOT NULL,
    reps             INTEGER,
    weight_kg        DECIMAL(6, 2),
    duration_seconds INTEGER,
    distance_meters  DECIMAL(10, 2),
    rpe              DECIMAL(3, 1),
    notes            VARCHAR(256),
    created_at       TIMESTAMPTZ    NOT NULL DEFAULT NOW(),

    CONSTRAINT workout_sets_workout_id_fkey
        FOREIGN KEY (workout_id) REFERENCES workouts (id) ON DELETE CASCADE,
    CONSTRAINT workout_sets_exercise_id_fkey
        FOREIGN KEY (exercise_id) REFERENCES exercises (id) ON DELETE RESTRICT,
    CONSTRAINT workout_sets_set_number_check
        CHECK (set_number >= 1),
    CONSTRAINT workout_sets_rpe_check
        CHECK (rpe BETWEEN 1.0 AND 10.0),
    CONSTRAINT workout_sets_weight_check
        CHECK (weight_kg IS NULL OR weight_kg >= 0),
    CONSTRAINT workout_sets_reps_check
        CHECK (reps IS NULL OR reps >= 0)
);

CREATE INDEX IF NOT EXISTS idx_workout_sets_workout_id  ON workout_sets (workout_id);
CREATE INDEX IF NOT EXISTS idx_workout_sets_exercise_id ON workout_sets (exercise_id);

COMMENT ON TABLE  workout_sets                  IS 'Séries individuais de um treino — força (reps+weight) ou cardio (duration+distance).';
COMMENT ON COLUMN workout_sets.set_number       IS 'Número da série dentro do exercício neste treino (começa em 1).';
COMMENT ON COLUMN workout_sets.rpe              IS 'Rate of Perceived Exertion: 1 (esforço mínimo) – 10 (esforço máximo). Opcional.';
COMMENT ON COLUMN workout_sets.duration_seconds IS 'Duração em segundos — usado para cardio, isometria (prancha) e exercícios por tempo.';
COMMENT ON COLUMN workout_sets.distance_meters  IS 'Distância em metros — usado para corrida, ciclismo, remo ergométrico.';

-- =============================================================================
-- body_measurements
-- =============================================================================
-- Medidas corporais periódicas do usuário. Todos os campos de medida são
-- nullable — o usuário registra apenas o que mediu na sessão.
-- measured_at permite múltiplos registros por dia (manhã/noite, em jejum, etc).
-- =============================================================================
CREATE TABLE IF NOT EXISTS body_measurements (
    id               UUID           PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          UUID           NOT NULL,
    weight_kg        DECIMAL(5, 2),
    body_fat_pct     DECIMAL(4, 1),
    muscle_mass_kg   DECIMAL(5, 2),
    chest_cm         DECIMAL(5, 1),
    waist_cm         DECIMAL(5, 1),
    hip_cm           DECIMAL(5, 1),
    arm_cm           DECIMAL(5, 1),
    thigh_cm         DECIMAL(5, 1),
    notes            TEXT,
    measured_at      TIMESTAMPTZ    NOT NULL DEFAULT NOW(),

    CONSTRAINT body_measurements_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT body_measurements_weight_check
        CHECK (weight_kg IS NULL OR weight_kg > 0),
    CONSTRAINT body_measurements_body_fat_check
        CHECK (body_fat_pct IS NULL OR body_fat_pct BETWEEN 1 AND 70),
    CONSTRAINT body_measurements_muscle_mass_check
        CHECK (muscle_mass_kg IS NULL OR muscle_mass_kg > 0)
);

CREATE INDEX IF NOT EXISTS idx_body_measurements_user_measured ON body_measurements (user_id, measured_at DESC);

COMMENT ON TABLE  body_measurements                IS 'Medidas corporais periódicas — todos os campos são opcionais exceto user_id.';
COMMENT ON COLUMN body_measurements.body_fat_pct   IS 'Percentual de gordura corporal: 1–70%. Medido por bioimpedância ou dobras cutâneas.';
COMMENT ON COLUMN body_measurements.muscle_mass_kg IS 'Massa muscular em kg — calculada pela balança de bioimpedância.';
COMMENT ON COLUMN body_measurements.measured_at    IS 'Momento da medição. Permite múltiplos registros por dia (jejum vs. pós-refeição).';

-- =============================================================================
-- nutrition_logs
-- =============================================================================
-- Registro de refeições e ingestão de macronutrientes. Campos de macros são
-- opcionais — o usuário pode registrar apenas a descrição sem valores exatos.
-- O agente calcula totais diários via SUM agrupado por DATE(logged_at).
-- =============================================================================
CREATE TABLE IF NOT EXISTS nutrition_logs (
    id          UUID           PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID           NOT NULL,
    meal_type   VARCHAR(16)    NOT NULL,
    description TEXT,
    calories    INTEGER,
    protein_g   DECIMAL(6, 1),
    carbs_g     DECIMAL(6, 1),
    fat_g       DECIMAL(6, 1),
    logged_at   TIMESTAMPTZ    NOT NULL DEFAULT NOW(),

    CONSTRAINT nutrition_logs_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT nutrition_logs_meal_type_check
        CHECK (meal_type IN ('breakfast', 'lunch', 'dinner', 'snack', 'pre_workout', 'post_workout')),
    CONSTRAINT nutrition_logs_calories_check
        CHECK (calories IS NULL OR calories >= 0),
    CONSTRAINT nutrition_logs_protein_check
        CHECK (protein_g IS NULL OR protein_g >= 0),
    CONSTRAINT nutrition_logs_carbs_check
        CHECK (carbs_g IS NULL OR carbs_g >= 0),
    CONSTRAINT nutrition_logs_fat_check
        CHECK (fat_g IS NULL OR fat_g >= 0)
);

CREATE INDEX IF NOT EXISTS idx_nutrition_logs_user_logged ON nutrition_logs (user_id, logged_at DESC);
CREATE INDEX IF NOT EXISTS idx_nutrition_logs_meal_type   ON nutrition_logs (user_id, meal_type);

COMMENT ON TABLE  nutrition_logs             IS 'Log de refeições e macronutrientes — campos de macro são opcionais.';
COMMENT ON COLUMN nutrition_logs.meal_type   IS 'Tipo da refeição: breakfast, lunch, dinner, snack, pre_workout, post_workout.';
COMMENT ON COLUMN nutrition_logs.description IS 'Descrição livre da refeição — pode ser detalhada ou apenas "almoço no restaurante".';

-- =============================================================================
-- diet_plans
-- =============================================================================
-- Plano alimentar ativo do usuário com metas de macronutrientes por dia.
-- Apenas um plano deve estar is_active = TRUE por vez — enforçado pelo
-- UNIQUE INDEX parcial abaixo e pela aplicação ao ativar um novo plano.
-- =============================================================================
CREATE TABLE IF NOT EXISTS diet_plans (
    id               UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          UUID         NOT NULL,
    name             VARCHAR(128) NOT NULL,
    goal             VARCHAR(32)  NOT NULL,
    target_calories  INTEGER      NOT NULL,
    target_protein_g INTEGER      NOT NULL,
    target_carbs_g   INTEGER      NOT NULL,
    target_fat_g     INTEGER      NOT NULL,
    is_active        BOOLEAN      NOT NULL DEFAULT TRUE,
    notes            TEXT,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT diet_plans_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT diet_plans_goal_check
        CHECK (goal IN ('cut', 'bulk', 'maintain', 'recomp')),
    CONSTRAINT diet_plans_calories_check
        CHECK (target_calories > 0),
    CONSTRAINT diet_plans_protein_check
        CHECK (target_protein_g >= 0),
    CONSTRAINT diet_plans_carbs_check
        CHECK (target_carbs_g >= 0),
    CONSTRAINT diet_plans_fat_check
        CHECK (target_fat_g >= 0)
);

CREATE INDEX IF NOT EXISTS idx_diet_plans_user_active ON diet_plans (user_id, is_active);

-- Garante no banco que apenas um plano pode estar ativo por usuário
CREATE UNIQUE INDEX IF NOT EXISTS idx_diet_plans_one_active_per_user
    ON diet_plans (user_id) WHERE is_active = TRUE;

CREATE OR REPLACE TRIGGER trg_diet_plans_updated_at
    BEFORE UPDATE ON diet_plans
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

COMMENT ON TABLE  diet_plans                  IS 'Planos alimentares com metas de macros diários. Um ativo por vez (enforçado pela app).';
COMMENT ON COLUMN diet_plans.goal             IS 'Objetivo do plano: cut (perda de gordura), bulk (ganho de massa), maintain, recomp.';
COMMENT ON COLUMN diet_plans.target_calories  IS 'Meta calórica diária total em kcal.';
COMMENT ON COLUMN diet_plans.target_protein_g IS 'Meta de proteína diária em gramas.';
COMMENT ON COLUMN diet_plans.is_active        IS 'TRUE = plano em uso. A aplicação desativa o plano anterior ao ativar um novo.';
