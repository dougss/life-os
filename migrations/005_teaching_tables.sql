-- =============================================================================
-- Migration 005 — Teaching Tables
-- =============================================================================
-- Tabelas do agente Teaching: disciplinas, tópicos de aprendizado hierárquicos,
-- vocabulário com revisão espaçada (SM-2), sessões de estudo e respostas de
-- revisão para análise de desempenho.
-- Depende de: 001_core_tables.sql (users)
-- =============================================================================

-- =============================================================================
-- ALGORITMO SM-2 — Spaced Repetition
-- =============================================================================
-- O SM-2 (SuperMemo 2) determina o intervalo ótimo entre revisões de um card
-- com base na facilidade percebida (ease_factor) e no histórico de acertos.
--
-- Campos na tabela vocabulary:
--   ease_factor   — Fator de facilidade do card. Inicial: 2.50. Range: [1.30, ∞].
--                   Aumenta com boas respostas, diminui com erros.
--   interval_days — Dias até a próxima revisão.
--                   Repetição 0 (novo): 1 dia.
--                   Repetição 1: 6 dias.
--                   Repetição ≥ 2: round(interval_anterior × ease_factor).
--   repetitions   — Contador de revisões consecutivas bem-sucedidas (quality ≥ 3).
--                   Reset para 0 quando quality < 3 (resposta errada/difícil).
--
-- Fórmulas (executadas na camada de aplicação após cada revisão):
--
--   SE quality >= 3 (acerto):
--     new_ef   = max(1.30, ef + 0.1 - (5 - q) × (0.08 + (5 - q) × 0.02))
--     new_reps = repetitions + 1
--     new_interval = CASE
--       WHEN new_reps = 1 THEN 1
--       WHEN new_reps = 2 THEN 6
--       ELSE round(interval_days × new_ef)
--     END
--
--   SE quality < 3 (erro):
--     new_ef       = max(1.30, ef - 0.20)   -- penalidade por erro
--     new_reps     = 0                        -- reset sequência de acertos
--     new_interval = 1                        -- revisar no dia seguinte
--
--   next_review_at = NOW() + new_interval days
--
-- quality_rating (tabela review_responses): 0–5
--   0 = blackout total — não lembrou nada
--   1 = resposta errada, mas lembrou ao ver a resposta
--   2 = resposta errada, mas parecia familiar
--   3 = resposta correta com esforço significativo
--   4 = resposta correta com hesitação leve
--   5 = resposta correta, imediata e sem esforço
-- =============================================================================

-- =============================================================================
-- subjects
-- =============================================================================
-- Disciplinas de estudo do usuário. O agente Teaching pode gerenciar múltiplas
-- disciplinas (inglês, espanhol, programação funcional, etc.) com níveis
-- independentes. current_level e target_level guiam o agente na calibragem
-- de dificuldade dos materiais e exercícios.
-- =============================================================================
CREATE TABLE IF NOT EXISTS subjects (
    id              UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID         NOT NULL,
    name            VARCHAR(128) NOT NULL,
    description     TEXT,
    current_level   VARCHAR(32)  NOT NULL DEFAULT 'beginner',
    target_level    VARCHAR(32),
    is_active       BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT subjects_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT subjects_user_name_key
        UNIQUE (user_id, name),
    CONSTRAINT subjects_current_level_check
        CHECK (current_level IN ('beginner', 'elementary', 'intermediate', 'upper_intermediate', 'advanced', 'fluent')),
    CONSTRAINT subjects_target_level_check
        CHECK (target_level IS NULL OR target_level IN ('beginner', 'elementary', 'intermediate', 'upper_intermediate', 'advanced', 'fluent'))
);

CREATE INDEX IF NOT EXISTS idx_subjects_user_id ON subjects (user_id, is_active);

CREATE OR REPLACE TRIGGER trg_subjects_updated_at
    BEFORE UPDATE ON subjects
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

COMMENT ON TABLE  subjects               IS 'Disciplinas de estudo do usuário (inglês, espanhol, programação, etc.).';
COMMENT ON COLUMN subjects.current_level IS 'Nível atual do usuário na disciplina: beginner → fluent.';
COMMENT ON COLUMN subjects.target_level  IS 'Nível-alvo desejado pelo usuário. Guia a dificuldade dos exercícios gerados pelo agente.';

-- Seed: disciplinas padrão (inseridas via aplicação após criação do usuário)
-- INSERT INTO subjects (user_id, name, current_level, target_level) VALUES
--     (:user_id, 'Inglês', 'intermediate', 'fluent');

-- =============================================================================
-- learning_topics
-- =============================================================================
-- Tópicos de aprendizado hierárquicos dentro de uma disciplina. Permite
-- estruturar um currículo completo: Inglês → Gramática → Tempos Verbais →
-- Present Perfect. mastery_level (0–1) rastreia o domínio do tópico com
-- base em sessões e revisões.
-- =============================================================================
CREATE TABLE IF NOT EXISTS learning_topics (
    id               UUID           PRIMARY KEY DEFAULT gen_random_uuid(),
    subject_id       UUID           NOT NULL,
    parent_id        UUID,
    title            VARCHAR(256)   NOT NULL,
    description      TEXT,
    mastery_level    DECIMAL(3, 2)  NOT NULL DEFAULT 0,
    estimated_hours  DECIMAL(5, 1),
    notes            TEXT,
    is_completed     BOOLEAN        NOT NULL DEFAULT FALSE,
    created_at       TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ    NOT NULL DEFAULT NOW(),

    CONSTRAINT learning_topics_subject_id_fkey
        FOREIGN KEY (subject_id) REFERENCES subjects (id) ON DELETE CASCADE,
    CONSTRAINT learning_topics_parent_id_fkey
        FOREIGN KEY (parent_id) REFERENCES learning_topics (id),
    CONSTRAINT learning_topics_mastery_level_check
        CHECK (mastery_level BETWEEN 0 AND 1),
    CONSTRAINT learning_topics_estimated_hours_check
        CHECK (estimated_hours IS NULL OR estimated_hours > 0)
);

CREATE INDEX IF NOT EXISTS idx_learning_topics_subject_id ON learning_topics (subject_id);
CREATE INDEX IF NOT EXISTS idx_learning_topics_parent_id  ON learning_topics (parent_id) WHERE parent_id IS NOT NULL;

CREATE OR REPLACE TRIGGER trg_learning_topics_updated_at
    BEFORE UPDATE ON learning_topics
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

COMMENT ON TABLE  learning_topics                 IS 'Tópicos de aprendizado com hierarquia via parent_id e rastreamento de domínio.';
COMMENT ON COLUMN learning_topics.parent_id       IS 'NULL = tópico raiz da disciplina. Preenchido = subtópico (ex: Gramática → Present Perfect).';
COMMENT ON COLUMN learning_topics.mastery_level   IS 'Nível de domínio: 0.0 (não estudado) – 1.0 (dominado). Atualizado após sessões de revisão.';
COMMENT ON COLUMN learning_topics.estimated_hours IS 'Estimativa de horas para dominar o tópico — usada pelo agente para planejar o currículo.';
COMMENT ON COLUMN learning_topics.is_completed    IS 'TRUE quando mastery_level >= 0.85 e o usuário confirma o domínio do tópico.';

-- =============================================================================
-- vocabulary
-- =============================================================================
-- Cards de vocabulário com suporte completo ao algoritmo de revisão espaçada
-- SM-2. Cada card é uma palavra/expressão com tradução, pronúncia, exemplo e
-- contexto. Os campos SM-2 são atualizados pela aplicação após cada revisão
-- com base na fórmula descrita no cabeçalho desta migration.
-- =============================================================================
CREATE TABLE IF NOT EXISTS vocabulary (
    id                UUID          PRIMARY KEY DEFAULT gen_random_uuid(),
    subject_id        UUID          NOT NULL,
    word              VARCHAR(256)  NOT NULL,
    translation       VARCHAR(256),
    pronunciation     VARCHAR(256),
    example_sentence  TEXT,
    context_notes     TEXT,
    difficulty_level  INTEGER       NOT NULL DEFAULT 3,

    -- Campos SM-2: atualizados pela aplicação após cada revisão
    ease_factor       DECIMAL(4, 2) NOT NULL DEFAULT 2.50,
    interval_days     INTEGER       NOT NULL DEFAULT 0,
    repetitions       INTEGER       NOT NULL DEFAULT 0,
    next_review_at    TIMESTAMPTZ   NOT NULL DEFAULT NOW(),
    last_reviewed_at  TIMESTAMPTZ,

    created_at        TIMESTAMPTZ   NOT NULL DEFAULT NOW(),
    updated_at        TIMESTAMPTZ   NOT NULL DEFAULT NOW(),

    CONSTRAINT vocabulary_subject_id_fkey
        FOREIGN KEY (subject_id) REFERENCES subjects (id) ON DELETE CASCADE,
    CONSTRAINT vocabulary_difficulty_level_check
        CHECK (difficulty_level BETWEEN 1 AND 5),
    CONSTRAINT vocabulary_ease_factor_check
        CHECK (ease_factor >= 1.30),
    CONSTRAINT vocabulary_interval_days_check
        CHECK (interval_days >= 0),
    CONSTRAINT vocabulary_repetitions_check
        CHECK (repetitions >= 0)
);

CREATE OR REPLACE TRIGGER trg_vocabulary_updated_at
    BEFORE UPDATE ON vocabulary
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- Index principal para o agente buscar cards prontos para revisão
CREATE INDEX IF NOT EXISTS idx_vocabulary_subject_review ON vocabulary (subject_id, next_review_at ASC);
CREATE INDEX IF NOT EXISTS idx_vocabulary_next_review_at ON vocabulary (next_review_at ASC) WHERE repetitions > 0;

COMMENT ON TABLE  vocabulary                   IS 'Cards de vocabulário com revisão espaçada SM-2. Ver cabeçalho da migration para fórmula.';
COMMENT ON COLUMN vocabulary.difficulty_level  IS 'Dificuldade subjetiva: 1 (trivial) – 5 (muito difícil). Usada na seleção inicial de cards.';
COMMENT ON COLUMN vocabulary.ease_factor       IS 'SM-2: fator de facilidade. Inicial: 2.50. Mínimo: 1.30. Sobe com boas respostas, desce com erros.';
COMMENT ON COLUMN vocabulary.interval_days     IS 'SM-2: dias até próxima revisão. 0 = card novo. Cresce exponencialmente com acertos consecutivos.';
COMMENT ON COLUMN vocabulary.repetitions       IS 'SM-2: acertos consecutivos. Reset para 0 em qualquer erro (quality < 3).';
COMMENT ON COLUMN vocabulary.next_review_at    IS 'SM-2: timestamp da próxima revisão agendada. Cards com next_review_at <= NOW() estão prontos.';
COMMENT ON COLUMN vocabulary.last_reviewed_at  IS 'Timestamp da última revisão. NULL = card nunca revisado (novo).';
COMMENT ON COLUMN vocabulary.pronunciation     IS 'Transcrição fonética (IPA) ou pronúncia em português: ex: /ˌɪn.tɪˈɡrɪ.ti/ ou "in-TEG-ri-ti".';
COMMENT ON COLUMN vocabulary.context_notes     IS 'Notas do agente ou do usuário sobre uso, collocations, falsos cognatos, registro formal/informal.';

-- =============================================================================
-- study_sessions
-- =============================================================================
-- Sessões de estudo do usuário. Uma sessão agrupa múltiplas revisões de cards
-- (review_responses) ou atividades de prática. cards_reviewed e cards_correct
-- são desnormalizados para consulta rápida de performance sem JOIN.
-- =============================================================================
CREATE TABLE IF NOT EXISTS study_sessions (
    id              UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID         NOT NULL,
    subject_id      UUID         NOT NULL,
    topic_id        UUID,
    session_type    VARCHAR(32)  NOT NULL,
    duration_minutes INTEGER     NOT NULL,
    cards_reviewed  INTEGER      NOT NULL DEFAULT 0,
    cards_correct   INTEGER      NOT NULL DEFAULT 0,
    notes           TEXT,
    started_at      TIMESTAMPTZ  NOT NULL,
    completed_at    TIMESTAMPTZ,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT study_sessions_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT study_sessions_subject_id_fkey
        FOREIGN KEY (subject_id) REFERENCES subjects (id),
    CONSTRAINT study_sessions_topic_id_fkey
        FOREIGN KEY (topic_id) REFERENCES learning_topics (id),
    CONSTRAINT study_sessions_session_type_check
        CHECK (session_type IN ('lesson', 'review', 'practice', 'conversation', 'test')),
    CONSTRAINT study_sessions_duration_check
        CHECK (duration_minutes >= 0),
    CONSTRAINT study_sessions_cards_check
        CHECK (cards_correct <= cards_reviewed),
    CONSTRAINT study_sessions_completed_after_started_check
        CHECK (completed_at IS NULL OR completed_at >= started_at)
);

CREATE INDEX IF NOT EXISTS idx_study_sessions_user_id    ON study_sessions (user_id, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_study_sessions_subject_id ON study_sessions (subject_id, started_at DESC);

-- Trigger para atualizar updated_at ao finalizar sessão (completed_at, cards_reviewed, etc.)
CREATE OR REPLACE TRIGGER trg_study_sessions_updated_at
    BEFORE UPDATE ON study_sessions
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

COMMENT ON TABLE  study_sessions                  IS 'Sessões de estudo — agrupa revisões de cards e atividades de prática.';
COMMENT ON COLUMN study_sessions.session_type     IS 'lesson: aula nova; review: revisão SM-2; practice: exercícios livres; conversation: conversa; test: avaliação.';
COMMENT ON COLUMN study_sessions.cards_reviewed   IS 'Total de cards revisados na sessão (desnormalizado para leitura rápida).';
COMMENT ON COLUMN study_sessions.cards_correct    IS 'Total de acertos na sessão — base para calcular taxa de acerto (cards_correct / cards_reviewed).';
COMMENT ON COLUMN study_sessions.topic_id         IS 'NULL = sessão de vocabulário geral; preenchido = sessão focada em tópico específico.';
COMMENT ON COLUMN study_sessions.updated_at       IS 'Atualizado automaticamente via trigger ao registrar completed_at ou corrigir cards.';

-- =============================================================================
-- review_responses
-- =============================================================================
-- Respostas individuais dentro de uma sessão de revisão. quality_rating (0–5)
-- é o input direto para o algoritmo SM-2 — atualiza ease_factor,
-- interval_days e repetitions na tabela vocabulary após cada resposta.
-- Vinculado opcionalmente a um card (vocabulary_id) ou a um tópico (topic_id).
-- =============================================================================
CREATE TABLE IF NOT EXISTS review_responses (
    id                     UUID           PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id             UUID           NOT NULL,
    vocabulary_id          UUID,
    topic_id               UUID,
    question               TEXT           NOT NULL,
    user_answer            TEXT,
    correct_answer         TEXT,
    is_correct             BOOLEAN        NOT NULL,
    quality_rating         INTEGER        NOT NULL,
    response_time_seconds  DECIMAL(6, 2),
    created_at             TIMESTAMPTZ    NOT NULL DEFAULT NOW(),

    CONSTRAINT review_responses_session_id_fkey
        FOREIGN KEY (session_id) REFERENCES study_sessions (id) ON DELETE CASCADE,
    CONSTRAINT review_responses_vocabulary_id_fkey
        FOREIGN KEY (vocabulary_id) REFERENCES vocabulary (id) ON DELETE RESTRICT,
    CONSTRAINT review_responses_topic_id_fkey
        FOREIGN KEY (topic_id) REFERENCES learning_topics (id) ON DELETE SET NULL,
    CONSTRAINT review_responses_quality_rating_check
        CHECK (quality_rating BETWEEN 0 AND 5),
    CONSTRAINT review_responses_response_time_check
        CHECK (response_time_seconds IS NULL OR response_time_seconds >= 0),
    CONSTRAINT review_responses_source_check
        CHECK (vocabulary_id IS NOT NULL OR topic_id IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_review_responses_session_id    ON review_responses (session_id);
CREATE INDEX IF NOT EXISTS idx_review_responses_vocabulary_id ON review_responses (vocabulary_id) WHERE vocabulary_id IS NOT NULL;

COMMENT ON TABLE  review_responses                    IS 'Respostas individuais de revisão — input para atualização do SM-2 em vocabulary.';
COMMENT ON COLUMN review_responses.quality_rating     IS 'Rating SM-2: 0=blackout, 1=errou/reconheceu, 2=errou/familiar, 3=acertou com esforço, 4=acertou hesitante, 5=acertou imediato.';
COMMENT ON COLUMN review_responses.is_correct         IS 'TRUE quando quality_rating >= 3. Desnormalizado para queries de acurácia sem threshold hardcoded.';
COMMENT ON COLUMN review_responses.response_time_seconds IS 'Tempo de resposta em segundos. Respostas rápidas e corretas podem receber quality_rating mais alto.';
COMMENT ON COLUMN review_responses.vocabulary_id      IS 'Preenchido em revisões de vocabulário — aciona atualização SM-2 na tabela vocabulary.';
COMMENT ON COLUMN review_responses.topic_id           IS 'Preenchido em exercícios de tópico — aciona atualização de mastery_level em learning_topics.';
