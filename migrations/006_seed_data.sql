-- =============================================================================
-- Migration 006 — Seed Data
-- =============================================================================
-- Dados iniciais para o sistema funcionar. Todas as operações são idempotentes
-- via ON CONFLICT DO NOTHING — pode ser re-executado sem efeitos colaterais.
-- Depende de: 001–005 (todas as tabelas devem existir)
-- =============================================================================

-- =============================================================================
-- 1. Usuário padrão (sistema single-tenant — apenas Douglas)
-- =============================================================================
INSERT INTO users (id, username, display_name, preferences)
VALUES (
    '00000000-0000-0000-0000-000000000001',
    'douglas',
    'Douglas',
    '{}'
)
ON CONFLICT (username) DO NOTHING;

-- =============================================================================
-- 2. Agentes do sistema
-- =============================================================================
INSERT INTO agents (slug, display_name, description, is_active)
VALUES
    ('life_purpose',   'Coach de Propósito de Vida',       'Ajuda com metas de longo prazo, propósito e direção',    TRUE),
    ('health_fitness', 'Personal Trainer & Nutricionista', 'Treinos, dieta, composição corporal',                    TRUE),
    ('finance',        'Consultor Financeiro',             'Investimentos, orçamento, liberdade financeira',          TRUE),
    ('teaching',       'Professor',                        'Ensino de inglês e outras disciplinas',                   TRUE)
ON CONFLICT (slug) DO NOTHING;

-- =============================================================================
-- 3. Áreas de vida padrão (Life Purpose)
-- Constraint: UNIQUE (user_id, name)
-- importance_rank: 1–10 conforme CHECK constraint
-- =============================================================================
INSERT INTO life_areas (user_id, name, description, importance_rank)
VALUES
    ('00000000-0000-0000-0000-000000000001', 'Carreira',        'Desenvolvimento profissional e propósito',  8),
    ('00000000-0000-0000-0000-000000000001', 'Saúde',           'Saúde física e mental',                     9),
    ('00000000-0000-0000-0000-000000000001', 'Finanças',        'Estabilidade e liberdade financeira',        7),
    ('00000000-0000-0000-0000-000000000001', 'Relacionamentos', 'Família, amigos, networking',                8),
    ('00000000-0000-0000-0000-000000000001', 'Aprendizado',     'Desenvolvimento pessoal e educação',         7)
ON CONFLICT (user_id, name) DO NOTHING;

-- =============================================================================
-- 4. Categorias financeiras padrão (Finance)
-- Constraint: UNIQUE NULLS NOT DISTINCT (user_id, parent_id, name)
-- Categorias raiz: parent_id IS NULL
-- =============================================================================
INSERT INTO budget_categories (user_id, parent_id, name, category_type)
VALUES
    ('00000000-0000-0000-0000-000000000001', NULL, 'Moradia',       'expense'),
    ('00000000-0000-0000-0000-000000000001', NULL, 'Alimentação',   'expense'),
    ('00000000-0000-0000-0000-000000000001', NULL, 'Transporte',    'expense'),
    ('00000000-0000-0000-0000-000000000001', NULL, 'Saúde',         'expense'),
    ('00000000-0000-0000-0000-000000000001', NULL, 'Lazer',         'expense'),
    ('00000000-0000-0000-0000-000000000001', NULL, 'Educação',      'expense'),
    ('00000000-0000-0000-0000-000000000001', NULL, 'Investimentos', 'investment'),
    ('00000000-0000-0000-0000-000000000001', NULL, 'Renda',         'income')
ON CONFLICT ON CONSTRAINT budget_categories_user_name_key DO NOTHING;

-- =============================================================================
-- 5. Disciplina padrão (Teaching)
-- Constraint: UNIQUE (user_id, name)
-- current_level deve ser um dos valores válidos no CHECK constraint
-- =============================================================================
INSERT INTO subjects (user_id, name, description, current_level, target_level)
VALUES (
    '00000000-0000-0000-0000-000000000001',
    'Inglês',
    'Aprendizado de inglês',
    'intermediate',
    'fluent'
)
ON CONFLICT (user_id, name) DO NOTHING;
