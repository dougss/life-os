-- =============================================================================
-- Migration 002 — Life Purpose Tables
-- =============================================================================
-- Tabelas do agente Life Purpose: áreas de vida, metas hierárquicas, marcos
-- de progresso e reflexões com busca semântica por embedding.
-- Depende de: 001_core_tables.sql (users)
-- =============================================================================

-- =============================================================================
-- life_areas
-- =============================================================================
-- Áreas da vida do usuário usadas para categorizar metas. Cada área representa
-- um domínio de atenção e intenção (Carreira, Saúde, Relacionamentos, etc.).
-- importance_rank permite ao agente priorizar e contextualizar metas por área.
-- =============================================================================
CREATE TABLE IF NOT EXISTS life_areas (
    id               UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          UUID         NOT NULL,
    name             VARCHAR(128) NOT NULL,
    description      TEXT,
    importance_rank  INTEGER      NOT NULL DEFAULT 5,
    is_active        BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT life_areas_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT life_areas_user_name_key
        UNIQUE (user_id, name),
    CONSTRAINT life_areas_importance_rank_check
        CHECK (importance_rank BETWEEN 1 AND 10)
);

CREATE INDEX IF NOT EXISTS idx_life_areas_user_id ON life_areas (user_id, is_active);

CREATE OR REPLACE TRIGGER trg_life_areas_updated_at
    BEFORE UPDATE ON life_areas
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

COMMENT ON TABLE  life_areas                  IS 'Áreas de vida do usuário para categorizar metas (Carreira, Saúde, Finanças...).';
COMMENT ON COLUMN life_areas.importance_rank  IS 'Prioridade da área na vida do usuário: 1 (baixa) – 10 (crítica). Usado pelo agente para contextualizar.';
COMMENT ON COLUMN life_areas.is_active        IS 'FALSE arquiva a área sem deletar metas associadas.';

-- Seed: áreas de vida padrão (inseridas após criação do primeiro usuário pela aplicação)
-- INSERT INTO life_areas (user_id, name, importance_rank) VALUES
--     (:user_id, 'Carreira',         8),
--     (:user_id, 'Saúde',            9),
--     (:user_id, 'Relacionamentos',  8),
--     (:user_id, 'Finanças',         7),
--     (:user_id, 'Espiritualidade',  6),
--     (:user_id, 'Aprendizado',      7),
--     (:user_id, 'Lazer',            5);

-- =============================================================================
-- goals
-- =============================================================================
-- Metas do usuário com suporte a hierarquia (parent_goal_id) para quebrar
-- objetivos grandes em sub-metas. O agente só cria metas após confirmação
-- explícita do usuário — nunca por inferência.
-- =============================================================================
CREATE TABLE IF NOT EXISTS goals (
    id              UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID         NOT NULL,
    life_area_id    UUID,
    parent_goal_id  UUID,
    title           VARCHAR(256) NOT NULL,
    description     TEXT,
    goal_type       VARCHAR(16)  NOT NULL DEFAULT 'medium_term',
    status          VARCHAR(16)  NOT NULL DEFAULT 'active',
    target_date     DATE,
    progress_pct    FLOAT        NOT NULL DEFAULT 0,
    metadata        JSONB        NOT NULL DEFAULT '{}',
    is_active       BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT goals_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT goals_life_area_id_fkey
        FOREIGN KEY (life_area_id) REFERENCES life_areas (id),
    CONSTRAINT goals_parent_goal_id_fkey
        FOREIGN KEY (parent_goal_id) REFERENCES goals (id),
    CONSTRAINT goals_goal_type_check
        CHECK (goal_type IN ('short_term', 'medium_term', 'long_term')),
    CONSTRAINT goals_status_check
        CHECK (status IN ('active', 'completed', 'paused', 'abandoned')),
    CONSTRAINT goals_progress_pct_check
        CHECK (progress_pct BETWEEN 0 AND 100)
);

CREATE INDEX IF NOT EXISTS idx_goals_user_status     ON goals (user_id, status);
CREATE INDEX IF NOT EXISTS idx_goals_life_area_id    ON goals (life_area_id) WHERE life_area_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_goals_parent_goal_id  ON goals (parent_goal_id) WHERE parent_goal_id IS NOT NULL;

CREATE OR REPLACE TRIGGER trg_goals_updated_at
    BEFORE UPDATE ON goals
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

COMMENT ON TABLE  goals                  IS 'Metas do usuário com hierarquia via parent_goal_id.';
COMMENT ON COLUMN goals.life_area_id     IS 'Área de vida associada. NULL = meta sem categorização de área.';
COMMENT ON COLUMN goals.parent_goal_id   IS 'Meta pai para hierarquia: objetivo grande → sub-metas menores.';
COMMENT ON COLUMN goals.goal_type        IS 'Horizonte temporal: short_term (<3 meses), medium_term (3–12 meses), long_term (>1 ano).';
COMMENT ON COLUMN goals.progress_pct     IS 'Progresso de 0 a 100. Atualizado pelo agente com base em marcos concluídos ou input do usuário.';
COMMENT ON COLUMN goals.metadata         IS 'Dados extras: motivação, obstáculos conhecidos, recursos necessários, notas do agente.';
COMMENT ON COLUMN goals.is_active        IS 'FALSE arquiva a meta sem impactar status — permite restaurar metas abandonadas.';

-- =============================================================================
-- milestones
-- =============================================================================
-- Marcos de progresso de uma meta. Quebram objetivos grandes em etapas
-- verificáveis. O agente registra completed_at quando o usuário confirma
-- a conclusão — nunca automaticamente.
-- is_active permite arquivar marcos sem deletar — consistente com demais tabelas.
-- =============================================================================
CREATE TABLE IF NOT EXISTS milestones (
    id             UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    goal_id        UUID         NOT NULL,
    title          VARCHAR(256) NOT NULL,
    description    TEXT,
    is_completed   BOOLEAN      NOT NULL DEFAULT FALSE,
    is_active      BOOLEAN      NOT NULL DEFAULT TRUE,
    target_date    DATE,
    completed_at   TIMESTAMPTZ,
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT milestones_goal_id_fkey
        FOREIGN KEY (goal_id) REFERENCES goals (id) ON DELETE CASCADE,
    CONSTRAINT milestones_completed_check
        CHECK (
            (is_completed = FALSE AND completed_at IS NULL) OR
            (is_completed = TRUE  AND completed_at IS NOT NULL)
        )
);

CREATE INDEX IF NOT EXISTS idx_milestones_goal_id ON milestones (goal_id, is_completed);

CREATE OR REPLACE TRIGGER trg_milestones_updated_at
    BEFORE UPDATE ON milestones
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

COMMENT ON TABLE  milestones                IS 'Marcos de progresso de uma meta — etapas verificáveis e com data.';
COMMENT ON COLUMN milestones.is_completed   IS 'TRUE somente após confirmação explícita do usuário na conversa.';
COMMENT ON COLUMN milestones.is_active      IS 'FALSE arquiva o marco sem deletar — soft delete consistente com demais tabelas.';
COMMENT ON COLUMN milestones.updated_at     IS 'Atualizado automaticamente via trigger ao editar título, data, status ou is_active.';
COMMENT ON COLUMN milestones.completed_at   IS 'Timestamp de conclusão — obrigatório quando is_completed = TRUE (enforçado por CHECK).';

-- =============================================================================
-- reflections
-- =============================================================================
-- Reflexões livres do usuário, vinculadas opcionalmente a uma meta.
-- mood_score e energy_level permitem rastrear padrões de bem-estar ao longo
-- do tempo. key_insights é um array de strings para facilitar busca.
-- embedding habilita busca semântica ("reflexões sobre procrastinação").
-- =============================================================================
CREATE TABLE IF NOT EXISTS reflections (
    id            UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       UUID         NOT NULL,
    goal_id       UUID,
    content       TEXT         NOT NULL,
    mood_score    INTEGER,
    energy_level  INTEGER,
    key_insights  TEXT[]       NOT NULL DEFAULT '{}',
    embedding     VECTOR(1536),
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT reflections_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT reflections_goal_id_fkey
        FOREIGN KEY (goal_id) REFERENCES goals (id) ON DELETE SET NULL,
    CONSTRAINT reflections_mood_score_check
        CHECK (mood_score BETWEEN 1 AND 10),
    CONSTRAINT reflections_energy_level_check
        CHECK (energy_level BETWEEN 1 AND 10)
);

CREATE INDEX IF NOT EXISTS idx_reflections_user_id  ON reflections (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_reflections_goal_id  ON reflections (goal_id) WHERE goal_id IS NOT NULL;

-- HNSW index para busca semântica: "reflita sobre X"
CREATE INDEX IF NOT EXISTS idx_reflections_embedding ON reflections
    USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

COMMENT ON TABLE  reflections                IS 'Reflexões do usuário com busca semântica por embedding.';
COMMENT ON COLUMN reflections.goal_id        IS 'NULL = reflexão livre não vinculada a nenhuma meta específica.';
COMMENT ON COLUMN reflections.mood_score     IS 'Humor no momento da reflexão: 1 (muito ruim) – 10 (excelente). Opcional.';
COMMENT ON COLUMN reflections.energy_level   IS 'Energia no momento da reflexão: 1 (esgotado) – 10 (muito energizado). Opcional.';
COMMENT ON COLUMN reflections.key_insights   IS 'Array de insights extraídos pelo agente ou pelo usuário para busca rápida.';
COMMENT ON COLUMN reflections.embedding      IS 'Vetor semântico do content para busca por similaridade cross-reflexões.';
