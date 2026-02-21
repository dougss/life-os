# ADR-005: PostgreSQL + pgvector como Banco Unificado

- **Status**: Accepted
- **Date**: 2026-02-21

---

## Context

O Life OS precisa persistir cinco categorias distintas de dados:

1. **Checkpoints do LangGraph** — estado serializado dos grafos por thread, necessário para multi-turn e recuperação de falhas
2. **Mensagens legíveis** — histórico de conversas para exibição na UI, busca e analytics
3. **Dados de domínio** — metas, treinos, transações financeiras, vocabulário de inglês
4. **Embeddings** — vetores de mensagens e memórias para busca semântica por similaridade
5. **Memória de longo prazo** — fatos e preferências do usuário que persistem entre conversas

O problema central é que os **checkpoints do LangGraph são blobs opacos**. O `PostgresSaver` serializa o estado completo do grafo em formato binário comprimido — não é possível consultar "quais mensagens estão neste thread" ou "qual agente respondeu" fazendo um `SELECT` nas tabelas de checkpoint. Elas existem para o LangGraph reconstituir estado, não para queries de produto.

Precisávamos de uma estratégia que:

- Permita ao LangGraph gerenciar seu próprio estado sem interferência
- Mantenha dados consultáveis para UI, busca e analytics
- Suporte busca semântica por similaridade sem adicionar outro sistema de banco
- Minimize a complexidade operacional de um servidor pessoal self-hosted

---

## Decision

Usaremos **PostgreSQL 16 com a extensão pgvector** como único banco de dados do sistema. Todos os dados — checkpoints do LangGraph, mensagens legíveis, domínio, embeddings e memória — vivem na mesma instância.

Redis permanece na stack exclusivamente para streaming de eventos e pub-sub do LangGraph — não como banco de dados persistente.

### O dual-write pattern e por que é necessário

O LangGraph persiste o estado de cada nó em suas próprias tabelas (`checkpoints`, `checkpoint_blobs`, `checkpoint_writes`). Essas tabelas são gerenciadas internamente — o schema é controlado pelo LangGraph e pode mudar entre versões. Não é seguro nem correto fazer queries de produto nelas.

```
┌─────────────────────────────────────────────────────────┐
│                    Invocação do supervisor               │
└──────────────────────────┬──────────────────────────────┘
                           │
                           ▼
          ┌────────────────────────────────┐
          │   LangGraph (interno)          │
          │   Escreve em checkpoints —     │
          │   blob binário, opaco          │
          └────────────────┬───────────────┘
                           │
                           ▼
          ┌────────────────────────────────┐
          │   Nosso código (dual-write)    │
          │   Escreve TAMBÉM em:           │
          │   • conversations              │
          │   • messages                   │
          │   • ai_interactions            │
          └────────────────────────────────┘
```

A cada turno de conversa, **nosso código** salva as mensagens nas tabelas legíveis em paralelo ao que o LangGraph salva nos checkpoints. As duas escritas são independentes — o LangGraph não sabe das nossas tabelas e nós não lemos os checkpoints para exibir histórico.

```python
# src/api/main.py — dual-write a cada invocação
async def chat(thread_id: str, user_message: str) -> AsyncIterator[str]:
    # 1. Salvar mensagem do usuário na tabela legível
    await db.execute(
        "INSERT INTO messages (conversation_id, role, content) VALUES ($1, 'user', $2)",
        conversation_id, user_message
    )

    # 2. Invocar o supervisor (LangGraph salva nos checkpoints internamente)
    chunks = []
    async for chunk in supervisor.astream(
        {"messages": [{"role": "user", "content": user_message}]},
        config={"configurable": {"thread_id": thread_id}}
    ):
        chunks.append(chunk)
        yield chunk   # streaming para o frontend

    # 3. Salvar resposta do assistente na tabela legível (dual-write)
    assistant_response = extract_final_message(chunks)
    await db.execute(
        "INSERT INTO messages (conversation_id, role, content) VALUES ($1, 'assistant', $2)",
        conversation_id, assistant_response
    )

    # 4. Salvar métricas de uso (ai_interactions)
    await db.execute(
        "INSERT INTO ai_interactions (conversation_id, agent_slug, model_name, ...) VALUES ...",
        ...
    )
```

### Tabelas gerenciadas pelo LangGraph (NÃO MODIFICAR)

Criadas por `checkpointer.setup()` — schema controlado pelo LangGraph:

```sql
-- Não tocar nestas tabelas. Apenas o LangGraph as escreve/lê.
checkpoints          -- estado completo do grafo por (thread_id, checkpoint_id)
checkpoint_blobs     -- channel values comprimidos
checkpoint_writes    -- writes pendentes de cada nó
checkpoint_migrations -- versão do schema interno
```

### Tabelas da aplicação (dual-write)

```sql
-- Escrita dupla: LangGraph escreve checkpoints, nós escrevemos aqui
conversations   -- thread_id (FK lógica para checkpoints), título, agente
messages        -- role, content, metadata de tool calls
ai_interactions -- audit log de cada chamada LLM (tokens, custo, latência)
memories        -- fatos e preferências extraídos das conversas
```

### Inicialização do checkpointer

```python
# src/shared/memory.py
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

async def get_checkpointer(conn_string: str) -> AsyncPostgresSaver:
    checkpointer = AsyncPostgresSaver.from_conn_string(conn_string)
    await checkpointer.setup()   # cria tabelas internas do LangGraph
    return checkpointer          # passa ao compile() do supervisor
```

### Design da tabela de embeddings

Embeddings ficam em tabela separada referenciando qualquer tabela de domínio via `source_table + source_id`. Dados raw nunca dependem de embeddings — o design permite reindexar com novo modelo sem alterar nenhuma tabela de domínio:

```sql
CREATE TABLE embeddings (
    id              UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    source_table    VARCHAR(64)  NOT NULL,   -- 'messages' | 'memories' | 'goals' | 'reflections'
    source_id       UUID         NOT NULL,
    embedding_model VARCHAR(128) NOT NULL,   -- 'text-embedding-3-small' | 'nomic-embed-text'
    vector          vector(1536) NOT NULL,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT embeddings_source_unique UNIQUE (source_table, source_id, embedding_model)
);

-- IVFFlat: melhor custo/benefício para < 1M vetores
-- lists = 100 é adequado até ~1M vetores (regra geral: sqrt(n_rows))
CREATE INDEX idx_embeddings_vector ON embeddings
    USING ivfflat (vector vector_cosine_ops)
    WITH (lists = 100);
```

Reindexar com um modelo novo não toca nas tabelas de domínio:

```sql
-- Remover embeddings do modelo antigo
DELETE FROM embeddings WHERE embedding_model = 'text-embedding-ada-002';

-- Regenerar com novo modelo (via job Python)
-- INSERT INTO embeddings (source_table, source_id, embedding_model, vector)
-- SELECT 'messages', id, 'text-embedding-3-small', embed(content)
-- FROM messages WHERE is_active = TRUE;
```

### Query de memória por similaridade

```python
# src/shared/memory.py — busca semântica nas memórias do usuário
async def search_memories(query: str, user_id: str, limit: int = 5) -> list[dict]:
    query_vector = await embed(query)   # mesmo modelo dos embeddings armazenados

    rows = await db.fetch("""
        SELECT m.content, m.memory_type, e.vector <=> $1 AS distance
        FROM memories m
        JOIN embeddings e ON e.source_table = 'memories' AND e.source_id = m.id
        WHERE m.user_id = $2
          AND e.embedding_model = 'text-embedding-3-small'
        ORDER BY e.vector <=> $1
        LIMIT $3
    """, query_vector, user_id, limit)

    return [dict(row) for row in rows]
```

---

## Alternatives Considered

### 1. SQLite para desenvolvimento, PostgreSQL para produção

Usar SQLite localmente para agilizar o setup e PostgreSQL apenas em produção — prática comum em projetos Django/Flask.

```python
# abordagem rejeitada
if ENV == "development":
    checkpointer = SqliteSaver.from_conn_string("./dev.db")
else:
    checkpointer = AsyncPostgresSaver.from_conn_string(DATABASE_URI)
```

**Razão para rejeição**: O LangGraph com múltiplas threads concorrentes causa contenção severa no SQLite — que usa lock em nível de arquivo. Cada nó do grafo que tenta escrever um checkpoint bloqueia todos os outros. Além disso, o SQLite não suporta `pgvector`, eliminando a busca semântica em desenvolvimento. O `MemorySaver` (in-memory) é a alternativa correta para testes unitários; para desenvolvimento local com o sistema completo, PostgreSQL desde o início elimina a classe inteira de bugs "funciona na minha máquina".

---

### 2. Supabase como backend gerenciado

Usar Supabase (PostgreSQL gerenciado + pgvector + Auth + Realtime) em vez de PostgreSQL self-hosted:

```python
# abordagem rejeitada
DATABASE_URI = "postgresql://postgres:[password]@db.[project].supabase.co:5432/postgres"
```

**Razão para rejeição**: O Life OS é um servidor pessoal self-hosted por escolha arquitetural — autonomia, privacidade e zero custo recorrente de infraestrutura são requisitos. Supabase introduz dependência de serviço externo (conta, billing, limites de plano gratuito), latência de rede para cada query de domínio, e risco de indisponibilidade de terceiro. O Docker Compose com `pgvector/pgvector:pg16` oferece o mesmo stack completo sem dependência externa.

---

### 3. PostgreSQL + banco vetorial dedicado (Pinecone, Weaviate, Qdrant)

Manter PostgreSQL para dados relacionais e checkpoints, e usar um banco vetorial especializado para embeddings e busca semântica:

```python
# abordagem rejeitada
from qdrant_client import QdrantClient

# Dois sistemas para gerenciar, monitorar e fazer backup
pg_pool = asyncpg.create_pool(DATABASE_URI)
qdrant = QdrantClient(host="localhost", port=6333)
```

**Razão para rejeição**: Adiciona um terceiro sistema de persistência para gerenciar, monitorar, versionar e incluir no backup. Para o volume de dados de um único usuário — estimando até ~100k vetores em um ano de uso — o pgvector com índice IVFFlat responde queries de similaridade em <10ms, indistinguível de um banco vetorial dedicado nessa escala. Bancos especializados como Qdrant superam pgvector apenas acima de ~5M vetores com alta concorrência de escrita. Além disso, com PostgreSQL unificado é possível fazer JOINs entre vetores e dados relacionais em uma única query — impossível com banco vetorial separado.

---

### 4. MongoDB como banco de documentos

Usar MongoDB para os dados de domínio semi-estruturados dos agentes, com PostgreSQL apenas para checkpoints:

```python
# abordagem rejeitada
from motor.motor_asyncio import AsyncIOMotorClient

# Dados de domínio em MongoDB, checkpoints em PostgreSQL
mongo = AsyncIOMotorClient(MONGODB_URI)
goals = mongo.life_os.goals
```

**Razão para rejeição**: O PostgreSQL com `JSONB` oferece a mesma flexibilidade de schema semi-estruturado (colunas `metadata JSONB`) com a vantagem adicional de suportar joins relacionais quando necessário — por exemplo, buscar todas as reflexões de uma meta específica com seus embeddings associados numa única query. MongoDB adicionaria um quarto sistema de persistência (MongoDB + PostgreSQL + Redis + Ollama) sem ganho real para o volume e estrutura dos dados do Life OS. A combinação `JSONB` + schema relacional é o melhor dos dois mundos no PostgreSQL.

---

## Consequences

### Positivas

- **Operação unificada**: um único `pg_dump` cobre 100% do estado persistente do sistema — checkpoints, mensagens, domínio, embeddings e memórias
- **Transações cross-domínio**: salvar uma mensagem e atualizar uma meta do Life Purpose no mesmo `BEGIN/COMMIT` sem saga pattern ou two-phase commit
- **Busca semântica sem infraestrutura adicional**: queries de memória por similaridade (`<=>` cosine distance) rodam no mesmo pool de conexões que as queries de domínio, com JOINs nativos entre vetores e dados estruturados
- **Reindexação não-destrutiva**: a tabela `embeddings` separada com `source_table + source_id + embedding_model` permite recriar vetores com novo modelo sem alterar dados raw — basta deletar os embeddings do modelo antigo e regenerar
- **Checkpoints isolados**: o LangGraph gerencia suas tabelas de forma independente; upgrades do LangGraph que mudam o schema de checkpoint não afetam nossas tabelas de domínio

### Negativas

- **pgvector requer configuração da extensão**: a extensão `vector` precisa ser instalada no PostgreSQL (`CREATE EXTENSION vector`) — resolvido usando a imagem Docker `pgvector/pgvector:pg16` e executando a criação na migration `001_core_tables.sql`
- **Performance de vetores em escala**: para coleções acima de ~5M vetores com alta concorrência, bancos especializados (Qdrant, Weaviate) superam o pgvector; irrelevante para um único usuário, mas deve ser reavaliado se o sistema crescer para múltiplos usuários
- **SPOF de instância única**: um único servidor PostgreSQL sem réplica de leitura é ponto único de falha — aceitável para servidor pessoal com backup diário via `pg_dump` + restore testado
- **Dual-write é responsabilidade do código**: a consistência entre checkpoints (LangGraph) e mensagens legíveis (nossa tabela) depende do código da API executar ambas as escritas corretamente; falha parcial deixa as tabelas dessincronizadas — mitigado com `try/finally` garantindo que a escrita nas tabelas legíveis ocorra mesmo em caso de erro no streaming
