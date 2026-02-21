-- =============================================================================
-- Migration 001 — Core Tables
-- =============================================================================
-- Tabelas fundamentais do Life OS: usuários, agentes, conversas, mensagens,
-- memórias de longo prazo, embeddings vetoriais e rastreamento de uso de LLM.
-- =============================================================================

-- Extensões necessárias
CREATE EXTENSION IF NOT EXISTS vector;       -- pgvector: busca por similaridade
CREATE EXTENSION IF NOT EXISTS "uuid-ossp"; -- gen_random_uuid() como fallback

-- Função utilitária para atualizar updated_at automaticamente
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- =============================================================================
-- users
-- =============================================================================
-- Usuário único do sistema (Life OS é single-tenant — apenas Douglas).
-- Armazenado como tabela para suportar futuras extensões e para FK de outras
-- tabelas sem hardcoding de user_id no código.
-- =============================================================================
CREATE TABLE IF NOT EXISTS users (
    id           UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    username     VARCHAR(64) NOT NULL,
    display_name VARCHAR(128) NOT NULL,
    preferences  JSONB       NOT NULL DEFAULT '{}',
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT users_username_key UNIQUE (username)
);

CREATE OR REPLACE TRIGGER trg_users_updated_at
    BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

COMMENT ON TABLE  users              IS 'Usuário único do sistema (single-tenant).';
COMMENT ON COLUMN users.preferences  IS 'Preferências de UI e comportamento: tema, idioma, notificações.';

-- =============================================================================
-- agents
-- =============================================================================
-- Registro dos agentes disponíveis no sistema. Populado na inicialização do
-- backend via AgentRegistry.discover() com base nos YAMLs de configuração.
-- Permite rastrear qual agente foi usado em cada conversa e monitorar custos.
-- =============================================================================
CREATE TABLE IF NOT EXISTS agents (
    id            UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    slug          VARCHAR(32)  NOT NULL,
    display_name  VARCHAR(128) NOT NULL,
    description   TEXT,
    system_prompt TEXT,
    config        JSONB        NOT NULL DEFAULT '{}',
    is_active     BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT agents_slug_key UNIQUE (slug)
);

CREATE OR REPLACE TRIGGER trg_agents_updated_at
    BEFORE UPDATE ON agents
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

COMMENT ON TABLE  agents              IS 'Agentes disponíveis no sistema, sincronizados com configs/agents/*.yaml.';
COMMENT ON COLUMN agents.slug         IS 'Identificador técnico do agente: life_purpose, health_fitness, finance, teaching.';
COMMENT ON COLUMN agents.config       IS 'Configuração de runtime: model, provider, temperature, tools.';
COMMENT ON COLUMN agents.is_active    IS 'FALSE desativa o agente sem deletar o histórico de conversas.';

-- =============================================================================
-- conversations
-- =============================================================================
-- Cada conversa corresponde a um thread do LangGraph (langgraph_thread_id).
-- O dual-write pattern mantém dados legíveis aqui enquanto o LangGraph
-- persiste o estado completo em suas tabelas internas de checkpoint.
-- =============================================================================
CREATE TABLE IF NOT EXISTS conversations (
    id                   UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id              UUID         NOT NULL,
    agent_id             UUID,
    langgraph_thread_id  VARCHAR(128) NOT NULL,
    title                VARCHAR(256),
    summary              TEXT,
    status               VARCHAR(16)  NOT NULL DEFAULT 'active',
    message_count        INTEGER      NOT NULL DEFAULT 0,
    metadata             JSONB        NOT NULL DEFAULT '{}',
    created_at           TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT conversations_langgraph_thread_id_key UNIQUE (langgraph_thread_id),
    CONSTRAINT conversations_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT conversations_agent_id_fkey
        FOREIGN KEY (agent_id) REFERENCES agents (id),
    CONSTRAINT conversations_status_check
        CHECK (status IN ('active', 'archived', 'deleted'))
);

CREATE INDEX IF NOT EXISTS idx_conversations_user_id   ON conversations (user_id);
CREATE INDEX IF NOT EXISTS idx_conversations_agent_id  ON conversations (agent_id);
CREATE INDEX IF NOT EXISTS idx_conversations_status    ON conversations (user_id, status);

CREATE OR REPLACE TRIGGER trg_conversations_updated_at
    BEFORE UPDATE ON conversations
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

COMMENT ON TABLE  conversations                      IS 'Threads de conversa — dual-write com checkpoints do LangGraph.';
COMMENT ON COLUMN conversations.langgraph_thread_id  IS 'thread_id usado no LangGraph configurable — chave de join com checkpoints.';
COMMENT ON COLUMN conversations.summary              IS 'Resumo gerado pelo LLM após N mensagens para contexto comprimido.';
COMMENT ON COLUMN conversations.message_count        IS 'Contador desnormalizado — incrementado/decrementado via trigger AFTER INSERT/DELETE em messages.';
COMMENT ON COLUMN conversations.metadata             IS 'Dados extras: agente ativo, último tool_call, flags de interrupt pendente.';

-- =============================================================================
-- messages
-- =============================================================================
-- Mensagens individuais de cada conversa. Dual-write: o LangGraph persiste o
-- estado em checkpoints (opaco), nós também salvamos aqui para leitura direta
-- pela UI, busca full-text e analytics de custo por conversa.
-- =============================================================================
CREATE TABLE IF NOT EXISTS messages (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID        NOT NULL,
    role            VARCHAR(16) NOT NULL,
    content         TEXT        NOT NULL,
    metadata        JSONB       NOT NULL DEFAULT '{}',
    token_count     INTEGER,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT messages_conversation_id_fkey
        FOREIGN KEY (conversation_id) REFERENCES conversations (id) ON DELETE CASCADE,
    CONSTRAINT messages_role_check
        CHECK (role IN ('user', 'assistant', 'tool', 'system'))
);

-- Index composto para paginação cronológica de mensagens por conversa
CREATE INDEX IF NOT EXISTS idx_messages_conversation_created ON messages (conversation_id, created_at);

COMMENT ON TABLE  messages              IS 'Mensagens individuais — dual-write com o estado do LangGraph.';
COMMENT ON COLUMN messages.role         IS 'Papel da mensagem: user, assistant, tool (resultado de tool call), system.';
COMMENT ON COLUMN messages.metadata     IS 'Dados extras: tool_calls, tool_call_id, name (para role=tool), finish_reason.';
COMMENT ON COLUMN messages.token_count  IS 'Total de tokens da mensagem, preenchido pela camada de aplicação após a chamada LLM.';

-- Trigger para manter message_count desnormalizado em conversations.
-- AFTER INSERT: incrementa +1. AFTER DELETE: decrementa -1 (mínimo 0).
-- Usar AFTER (não BEFORE) para garantir que a mensagem já foi confirmada no banco.
CREATE OR REPLACE FUNCTION update_conversation_message_count()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        UPDATE conversations
           SET message_count = message_count + 1
         WHERE id = NEW.conversation_id;
    ELSIF TG_OP = 'DELETE' THEN
        UPDATE conversations
           SET message_count = GREATEST(0, message_count - 1)
         WHERE id = OLD.conversation_id;
    END IF;
    RETURN NULL; -- AFTER trigger: valor de retorno é ignorado pela engine
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE TRIGGER trg_messages_update_count
    AFTER INSERT OR DELETE ON messages
    FOR EACH ROW EXECUTE FUNCTION update_conversation_message_count();

-- =============================================================================
-- memories
-- =============================================================================
-- Memórias de longo prazo do usuário, acessíveis entre conversas (cross-thread).
-- Complementa o PostgresStore do LangGraph com metadados ricos e busca vetorial.
-- importance define prioridade quando o contexto está limitado.
--
-- UNIQUE NULLS NOT DISTINCT em (user_id, agent_id, memory_type):
--   Garante uma entrada por tipo por contexto (global ou por agente), mesmo
--   quando agent_id é NULL (NULLS NOT DISTINCT trata NULL = NULL para fins de
--   unicidade — comportamento padrão de PG14+).
--   A aplicação deve usar ON CONFLICT DO UPDATE para consolidar memórias novas
--   do mesmo tipo na entrada existente (upsert pattern).
-- =============================================================================
CREATE TABLE IF NOT EXISTS memories (
    id           UUID          PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id      UUID          NOT NULL,
    agent_id     UUID,
    memory_type  VARCHAR(32)   NOT NULL,
    content      TEXT          NOT NULL,
    importance   FLOAT         NOT NULL DEFAULT 1.0,
    embedding    VECTOR(1536),
    is_active    BOOLEAN       NOT NULL DEFAULT TRUE,
    created_at   TIMESTAMPTZ   NOT NULL DEFAULT NOW(),
    updated_at   TIMESTAMPTZ   NOT NULL DEFAULT NOW(),

    CONSTRAINT memories_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT memories_agent_id_fkey
        FOREIGN KEY (agent_id) REFERENCES agents (id),
    CONSTRAINT memories_memory_type_check
        CHECK (memory_type IN ('fact', 'preference', 'goal', 'reflection', 'context')),
    CONSTRAINT memories_importance_check
        CHECK (importance >= 0 AND importance <= 2.0),
    CONSTRAINT memories_user_agent_type_key
        UNIQUE NULLS NOT DISTINCT (user_id, agent_id, memory_type)
);

CREATE INDEX IF NOT EXISTS idx_memories_user_id  ON memories (user_id, is_active);
CREATE INDEX IF NOT EXISTS idx_memories_agent_id ON memories (agent_id) WHERE agent_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_memories_type     ON memories (user_id, memory_type);

-- HNSW index para busca por similaridade semântica (cosine distance)
-- m=16, ef_construction=64 — bom custo/benefício para <100k vetores
CREATE INDEX IF NOT EXISTS idx_memories_embedding ON memories
    USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

CREATE OR REPLACE TRIGGER trg_memories_updated_at
    BEFORE UPDATE ON memories
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

COMMENT ON TABLE  memories             IS 'Memórias de longo prazo cross-thread. Complementa PostgresStore do LangGraph.';
COMMENT ON COLUMN memories.agent_id    IS 'NULL = memória global do usuário; preenchido = memória específica de um agente.';
COMMENT ON COLUMN memories.memory_type IS 'fact: dado factual; preference: preferência; goal: objetivo; reflection: reflexão; context: contexto situacional.';
COMMENT ON COLUMN memories.importance  IS 'Peso para priorização quando o contexto está limitado. Range: 0.0 (baixa) – 2.0 (crítica).';
COMMENT ON COLUMN memories.embedding   IS 'Vetor semântico do conteúdo para busca por similaridade. Gerado via text-embedding-3-small.';

-- =============================================================================
-- embeddings
-- =============================================================================
-- Tabela centralizada de embeddings vetoriais para qualquer registro do sistema.
-- Padrão source_table + source_id + embedding_model permite:
--   - reindexar com modelo novo sem alterar dados originais
--   - deletar embeddings obsoletos por modelo sem afetar registros-fonte
--   - manter múltiplos modelos em paralelo durante migrações
-- =============================================================================
CREATE TABLE IF NOT EXISTS embeddings (
    id              UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    source_table    VARCHAR(64)  NOT NULL,
    source_id       UUID         NOT NULL,
    embedding_model VARCHAR(128) NOT NULL,
    embedding       VECTOR(1536) NOT NULL,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT embeddings_source_key UNIQUE (source_table, source_id, embedding_model)
);

-- HNSW index para busca cross-table por similaridade semântica
CREATE INDEX IF NOT EXISTS idx_embeddings_embedding ON embeddings
    USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

CREATE INDEX IF NOT EXISTS idx_embeddings_source ON embeddings (source_table, source_id);

COMMENT ON TABLE  embeddings                 IS 'Embeddings vetoriais centralizados — agnóstico a tabela de origem.';
COMMENT ON COLUMN embeddings.source_table    IS 'Nome da tabela de origem: messages, memories, goals, reflections, vocabulary.';
COMMENT ON COLUMN embeddings.source_id       IS 'UUID do registro na tabela de origem.';
COMMENT ON COLUMN embeddings.embedding_model IS 'Modelo usado: text-embedding-3-small, text-embedding-3-large, nomic-embed-text.';

-- =============================================================================
-- ai_interactions
-- =============================================================================
-- Rastreamento de cada chamada LLM para auditoria de custo, latência e uso
-- por modelo/provider. Vinculado opcionalmente a uma mensagem específica.
-- Permite calcular custo total por conversa, agente e período.
-- =============================================================================
CREATE TABLE IF NOT EXISTS ai_interactions (
    id            UUID           PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id    UUID,
    provider      VARCHAR(32)    NOT NULL,
    model_name    VARCHAR(128)   NOT NULL,
    input_tokens  INTEGER        NOT NULL DEFAULT 0,
    output_tokens INTEGER        NOT NULL DEFAULT 0,
    latency_ms    INTEGER,
    cost_usd      DECIMAL(10, 6),
    created_at    TIMESTAMPTZ    NOT NULL DEFAULT NOW(),

    CONSTRAINT ai_interactions_message_id_fkey
        FOREIGN KEY (message_id) REFERENCES messages (id) ON DELETE SET NULL,
    CONSTRAINT ai_interactions_provider_check
        CHECK (provider IN ('anthropic', 'openai', 'ollama')),
    CONSTRAINT ai_interactions_input_tokens_check
        CHECK (input_tokens >= 0),
    CONSTRAINT ai_interactions_output_tokens_check
        CHECK (output_tokens >= 0),
    CONSTRAINT ai_interactions_cost_usd_check
        CHECK (cost_usd IS NULL OR cost_usd >= 0)
);

CREATE INDEX IF NOT EXISTS idx_ai_interactions_message_id ON ai_interactions (message_id) WHERE message_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_ai_interactions_created_at ON ai_interactions (created_at);
CREATE INDEX IF NOT EXISTS idx_ai_interactions_provider   ON ai_interactions (provider, model_name);

COMMENT ON TABLE  ai_interactions              IS 'Log de chamadas LLM para rastreamento de custo e latência por provider/modelo.';
COMMENT ON COLUMN ai_interactions.message_id   IS 'NULL quando a interação é interna (ex: geração de embedding, resumo de conversa).';
COMMENT ON COLUMN ai_interactions.cost_usd     IS 'Custo calculado pela aplicação com base nos tokens e preços do provider.';
COMMENT ON COLUMN ai_interactions.latency_ms   IS 'Latência total da chamada HTTP ao provider, em milissegundos.';
