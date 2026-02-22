-- =============================================================================
-- Migration 007 — Fix memories constraint for multi-fact storage
-- =============================================================================
-- A constraint UNIQUE (user_id, agent_id, memory_type) impedia múltiplas
-- memórias do mesmo tipo para o mesmo usuário/agente. Removemos para
-- permitir N fatos, N preferências, etc. por contexto.
-- Adicionamos index simples para buscas por tipo.
-- =============================================================================

ALTER TABLE memories DROP CONSTRAINT IF EXISTS memories_user_agent_type_key;

CREATE INDEX IF NOT EXISTS idx_memories_user_type
    ON memories (user_id, memory_type, is_active);
