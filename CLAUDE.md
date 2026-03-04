# CLAUDE.md — Life OS: Sistema Pessoal Multi-Agentes

> Este arquivo é o contexto principal do Claude Code para o projeto Life OS.
> Leia-o INTEIRO antes de executar qualquer tarefa.

---

## 🎯 Visão Geral do Projeto

**Life OS** é um sistema pessoal de agentes de IA construído com LangChain 1.x / LangGraph 1.x (Python) no backend e Next.js + assistant-ui no frontend. O sistema usa o **padrão supervisor com agentes-como-ferramentas** para orquestrar 4 agentes especializados:

1. **Life Purpose** — Coach de propósito de vida, metas de longo prazo, planejamento de futuro
2. **Health & Fitness** — Treinos, dieta, peso, composição corporal
3. **Finance** — Liberdade financeira, carteira de investimentos, orçamento
4. **Teaching** — Professor de inglês e outras disciplinas

O sistema roda em Docker (PostgreSQL + Redis + Backend + Frontend) em um Mac Mini M4 como servidor pessoal. Ollama roda **nativamente** (fora do Docker) para modelos locais.

---

## 🏗️ Decisões Arquiteturais (NÃO violar)

### Padrões obrigatórios

1. **Supervisor com agentes-como-ferramentas** — O supervisor é um agente que usa `create_agent` (de `langchain.agents`). Cada agente especializado é wrappado como `@tool` do supervisor. NÃO usar `langgraph-supervisor` package (menos controle de contexto).

2. **Provider-agnostic via `init_chat_model`** — NUNCA importar `ChatAnthropic` ou `ChatOpenAI` diretamente. Sempre usar:

   ```python
   from langchain.chat_models import init_chat_model
   model = init_chat_model("anthropic:claude-sonnet-4-5-20250929")
   ```

3. **Configuração via YAML** — Cada agente tem um arquivo `configs/agents/<slug>.yaml` que define model, provider, temperature, tools, e prompt_file. Adicionar novo agente = criar diretório + YAML + prompt. ZERO mudança no código existente.

4. **Dual-write pattern** — O LangGraph gerencia suas tabelas internas (checkpoints). Nós TAMBÉM salvamos mensagens em tabelas legíveis (`messages`, `conversations`) para UI, busca e analytics. NUNCA depender apenas dos checkpoints do LangGraph para consultar dados.

5. **System prompts como Markdown** — Prompts ficam em `prompts/<agent_slug>.md`, nunca hardcoded no Python.

6. **Embeddings separados dos dados** — Tabela `embeddings` separada com `source_table`, `source_id`, `embedding_model`. Dados raw nunca dependem de embeddings.

7. **Middleware para cross-cutting concerns** — Usar o sistema de middleware do LangChain 1.x para HITL (`HumanInTheLoopMiddleware`), error handling (`@wrap_tool_call`), e summarization. NÃO reimplementar esses patterns manualmente.

### Anti-patterns (NUNCA fazer)

- ❌ Criar agentes como classes complexas com herança profunda
- ❌ Usar SQLite (não escala para múltiplos threads do LangGraph)
- ❌ Hardcoded model names no código (usar YAML config)
- ❌ Salvar dados de domínio (metas, treinos, finanças) DENTRO de mensagens de chat
- ❌ Usar `MemorySaver` em produção (apenas para testes)
- ❌ Rodar Ollama dentro do Docker no Mac (5-6x mais lento)
- ❌ Importar `ChatAnthropic`/`ChatOpenAI` diretamente (usar `init_chat_model`)
- ❌ Envolver `interrupt()` em try/except
- ❌ Usar `langgraph-supervisor` package (usar agents-as-tools pattern)
- ❌ Importar de `langgraph.prebuilt` (deprecated — usar `langchain.agents`)
- ❌ Usar `create_react_agent` (deprecated — usar `create_agent`)

---

## 📁 Estrutura do Projeto

```
life-os/
├── CLAUDE.md                    # ← VOCÊ ESTÁ AQUI
├── README.md
├── pyproject.toml               # Python deps (poetry/uv)
├── langgraph.json               # Entry points dos grafos
├── .env.example                 # Template de variáveis
├── .env                         # Variáveis reais (NUNCA commitar)
│
├── src/
│   ├── __init__.py
│   ├── agents/
│   │   ├── __init__.py
│   │   ├── base.py              # create_agent_from_config() factory
│   │   ├── registry.py          # AgentRegistry com autodiscovery
│   │   ├── life_purpose/
│   │   │   ├── __init__.py
│   │   │   ├── graph.py         # Grafo LangGraph do agente
│   │   │   ├── tools.py         # @tool functions específicas
│   │   │   └── state.py         # TypedDict do state (se custom)
│   │   ├── health_fitness/
│   │   │   ├── __init__.py
│   │   │   ├── graph.py
│   │   │   ├── tools.py
│   │   │   └── state.py
│   │   ├── finance/
│   │   │   └── ... (mesma estrutura)
│   │   └── teaching/
│   │       └── ... (mesma estrutura)
│   │
│   ├── supervisor/
│   │   ├── __init__.py
│   │   └── graph.py             # Supervisor que orquestra agentes
│   │
│   ├── shared/
│   │   ├── __init__.py
│   │   ├── models.py            # init_chat_model factory
│   │   ├── memory.py            # PostgresSaver + PostgresStore setup
│   │   ├── database.py          # Connection pool, session management
│   │   └── tools.py             # Tools compartilhadas entre agentes
│   │
│   └── api/
│       ├── __init__.py
│       └── main.py              # FastAPI endpoints
│
├── configs/
│   ├── agents/
│   │   ├── life_purpose.yaml
│   │   ├── health_fitness.yaml
│   │   ├── finance.yaml
│   │   └── teaching.yaml
│   └── supervisor.yaml
│
├── prompts/
│   ├── supervisor.md
│   ├── life_purpose.md
│   ├── health_fitness.md
│   ├── finance.md
│   └── teaching.md
│
├── migrations/
│   ├── 001_core_tables.sql
│   ├── 002_life_purpose_tables.sql
│   ├── 003_health_fitness_tables.sql
│   ├── 004_finance_tables.sql
│   └── 005_teaching_tables.sql
│
├── tests/
│   ├── conftest.py              # Fixtures compartilhadas
│   ├── unit/
│   │   ├── test_agent_factory.py
│   │   ├── test_registry.py
│   │   └── agents/
│   │       ├── test_life_purpose_tools.py
│   │       └── ...
│   └── integration/
│       ├── test_supervisor_routing.py
│       └── test_agent_persistence.py
│
├── frontend/                    # Next.js app (separado)
│   ├── package.json
│   ├── next.config.js
│   ├── src/
│   │   ├── app/
│   │   ├── components/
│   │   └── lib/
│   └── ...
│
├── docker/
│   ├── docker-compose.yml
│   ├── Dockerfile.backend
│   └── Dockerfile.frontend
│
└── docs/
    ├── adr/
    │   ├── 001-supervisor-agents-as-tools.md
    │   ├── 002-monorepo-agent-registry.md
    │   ├── 003-provider-agnostic-init-chat-model.md
    │   ├── 004-ollama-native-not-docker.md
    │   ├── 005-postgresql-pgvector-unified.md
    │   ├── 006-testing-pyramid-llm.md
    │   ├── 007-yaml-config-md-prompts.md
    │   └── 008-nextjs-assistant-ui-frontend.md
    ├── architecture/
    │   ├── c4-level1-context.mermaid
    │   ├── c4-level2-container.mermaid
    │   └── c4-level3-component.mermaid
    ├── specs/
    │   ├── agent-life-purpose.md
    │   ├── agent-health-fitness.md
    │   ├── agent-finance.md
    │   └── agent-teaching.md
    └── api/
        └── openapi.yaml
```

---

## 🔧 Stack Técnica

### Backend

- **Python 3.12+**
- **LangChain >= 1.0** — Framework de agentes com create_agent, middleware, tools (inclui LangGraph 1.x como dependência)
- **LangGraph >= 1.0** — Runtime de grafos (incluído via langchain; imports de checkpoint ainda via `langgraph.*`)
- **FastAPI** — API HTTP (se necessário além do LangGraph Server)
- **PostgreSQL 16 + pgvector** — Banco unificado (dados + embeddings + checkpoints)
- **Redis 7** — Streaming/pub-sub do LangGraph
- **pytest** — TDD obrigatório

### Frontend

- **Next.js 15** (App Router, TypeScript)
- **assistant-ui** — Runtime de chat com integração nativa LangGraph
- **shadcn/ui** — Componentes UI
- **Tailwind CSS** — Styling
- **Zustand** — Client state
- **TanStack Query** — Server state (REST APIs)

### Infra

- **Docker Compose** — Orquestração local
- **Ollama** — Modelos locais (roda NATIVO no host, não no Docker)

---

## 🧪 Workflow TDD

### Ciclo obrigatório: RED → GREEN → REFACTOR

1. **RED** — Escrever teste que falha descrevendo o comportamento esperado
2. **GREEN** — Implementar o mínimo para o teste passar
3. **REFACTOR** — Melhorar o código mantendo testes verdes

### Pirâmide de testes

| Nível           | O que                                  | Como                       | Quando      |
| --------------- | -------------------------------------- | -------------------------- | ----------- |
| **Unit**        | Tools, reducers, factories, validators | Mock do LLM, funções puras | Todo commit |
| **Component**   | Fluxo de grafo individual, routing     | `MemorySaver`, dados fake  | Todo PR     |
| **Integration** | Multi-agente, supervisor routing       | LLM real (gated)           | Diário      |

### Padrões de teste LangGraph

```python
# Unit test — tool isolada
def test_track_goal_creates_goal():
    result = track_goal.invoke({"title": "Aprender inglês", "deadline": "2025-12-31"})
    assert "criada" in result.lower()

# Component test — agente com InMemorySaver
def test_life_purpose_agent_responds():
    from langchain.agents import create_agent
    from langgraph.checkpoint.memory import InMemorySaver
    agent = create_agent(model, tools=life_purpose_tools, checkpointer=InMemorySaver())
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "Quais são minhas metas?"}]},
        config={"configurable": {"thread_id": "test-1"}}
    )
    assert len(result["messages"]) > 1

# Integration test — supervisor routing
def test_supervisor_routes_health_query():
    result = supervisor.invoke(
        {"messages": [{"role": "user", "content": "Preciso de um treino de peito"}]},
        config={"configurable": {"thread_id": "test-route"}}
    )
    # Verificar que tool correta foi chamada (health agent)
    tool_calls = [m for m in result["messages"] if hasattr(m, "tool_calls")]
    assert any("health" in str(tc) for tc in tool_calls)
```

### Asserções para LLM (não-determinístico)

- ✅ Verificar que a tool correta foi chamada
- ✅ Verificar estrutura da resposta (tem os campos obrigatórios?)
- ✅ Verificar side effects no banco (registro foi criado?)
- ✅ Usar `temperature=0` para maior reprodutibilidade
- ❌ NUNCA comparar strings exatas de respostas LLM

---

## 📝 Convenções de Código

### Python

```python
# Imports organizados: stdlib → third-party → local
import os
from typing import Annotated

from langchain_core.tools import tool
from langgraph.graph import StateGraph

from src.shared.models import get_model

# Type hints obrigatórios em funções públicas
def create_agent_from_config(config_path: str) -> CompiledGraph:
    ...

# Docstrings em tools (o LLM usa como contexto)
@tool
def log_workout(exercise: str, sets: int, reps: int, weight_kg: float) -> str:
    """Registrar um exercício do treino atual.

    Args:
        exercise: Nome do exercício (ex: 'Supino reto')
        sets: Número de séries
        reps: Número de repetições por série
        weight_kg: Peso em quilogramas
    """
    ...
```

### SQL

```sql
-- Tabelas sempre em snake_case plural
-- PKs sempre UUID com gen_random_uuid()
-- Timestamps sempre TIMESTAMPTZ
-- Soft delete com is_active BOOLEAN
-- JSONB para dados semi-estruturados
-- Constraints nomeadas explicitamente

CREATE TABLE goals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id),
    title VARCHAR(256) NOT NULL,
    metadata JSONB DEFAULT '{}',
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);
```

### YAML configs

```yaml
# configs/agents/life_purpose.yaml
name: "life_purpose"
display_name: "Coach de Propósito de Vida"
model:
  name: "claude-sonnet-4-5-20250929"
  provider: "anthropic"
  temperature: 0.3
prompt_file: "prompts/life_purpose.md"
tools:
  - name: "track_goal"
    module: "src.agents.life_purpose.tools"
  - name: "list_goals"
    module: "src.agents.life_purpose.tools"
  - name: "reflect"
    module: "src.agents.life_purpose.tools"
```

---

## 🗄️ Banco de Dados

### Tabelas do LangGraph (NÃO MODIFICAR)

Criadas por `checkpointer.setup()`:

- `checkpoints` — Estado serializado por thread
- `checkpoint_blobs` — Channel values comprimidos
- `checkpoint_writes` — Writes pendentes
- `checkpoint_migrations` — Versão do schema

### Tabelas da aplicação

**Core**: `users`, `agents`, `conversations`, `messages`, `memories`, `embeddings`, `ai_interactions`

**Life Purpose**: `life_areas`, `goals`, `milestones`, `reflections`

**Health/Fitness**: `exercises`, `workouts`, `workout_sets`, `body_measurements`, `nutrition_logs`, `diet_plans`

**Finance**: `financial_accounts`, `transactions`, `budget_categories`, `investment_holdings`, `financial_goals`, `net_worth_snapshots`

**Teaching**: `subjects`, `learning_topics`, `vocabulary`, `study_sessions`, `review_responses`

### Padrão de acesso ao banco

```python
# SEMPRE usar async para DB no contexto de agentes
import asyncpg

async def get_user_goals(user_id: str) -> list[dict]:
    async with db_pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM goals WHERE user_id = $1 AND is_active = TRUE ORDER BY created_at DESC",
            user_id
        )
        return [dict(row) for row in rows]
```

---

## 🚀 Comandos Úteis

```bash
# Subir infra (dev local)
docker compose -f docker/docker-compose.yml up -d postgres redis

# Rodar migrations
psql $DATABASE_URI -f migrations/001_core_tables.sql

# Rodar testes
pytest tests/unit/ -v
pytest tests/integration/ -v --timeout=30

# Rodar backend (dev)
uvicorn src.api.main:app --reload --port 8000

# Rodar frontend (dev)
cd frontend && npm run dev

# Rodar LangGraph server (dev)
langgraph dev

# Server (Mac Mini — usa postgres/redis compartilhados)
make server-up       # Build + up (porta 3080)
make server-down     # Para Life OS
make server-logs     # Logs
make server-restart  # Restart completo
```

---

## 📋 Fases do Projeto

- [x] **Fase 0** — Planejamento e arquitetura (documento de arquitetura)
- [x] **Fase 1** — Documentação (ADRs, C4, specs, schema SQL, CLAUDE.md)
- [x] **Fase 2** — Infra (Docker Compose, migrations, health checks) ✅ v0.2.0
- [x] **Fase 3** — Backend core (model factory, registry, supervisor, memory, API, tests) ✅ v0.3.0
- [x] **Fase 4** — Primeiro agente completo (Life Purpose) com TDD ✅ v0.4.0
- [x] **Fase 5** — Frontend (Next.js + assistant-ui + streaming) ✅ v0.5.0
- [x] **Fase 6** — Demais agentes (Health, Finance, Teaching) ✅ v0.6.0
- [x] **Fase 7** — Dual-write + memória cross-agent + threads API ✅ v0.7.0
- [x] **Fase 8** — Docker production deploy (backend + frontend + nginx) ✅ v0.8.0
- [x] **Fase 9** — HITL + Error Handling Middleware ✅ v0.9.0
- [x] **Fase 10** — Frontend polish (markdown, mobile, welcome) ✅ v1.0.0

---

## 📋 Task Management

### Issue Templates
Toda task (feature, bug, ideia) DEVE ser criada como GitHub Issue usando os templates em `.github/ISSUE_TEMPLATE/`. Nunca criar issues sem template.

### Workflow
```
Ideia crua → task-creator agent analisa → Issue documentada → Board (Backlog → Ready → In Progress → Done)
```

### Criando tasks
- **Via Claude Code:** `Use the task-creator agent to create a task for: [descrição]`
- O task-creator lê o CLAUDE.md, pesquisa arquivos afetados, e cria a issue com todos os campos preenchidos.
- Issues só saem de `backlog` para `ready` quando todos os campos obrigatórios estão completos.

### Labels
Configuradas via `.github/scripts/setup-labels.sh`. Categorias: Type, Priority (P0-P4), Complexity (XS-XL), Status, Agent/Area.

### Executando tasks
Antes de implementar qualquer issue:
1. Ler a issue completa no GitHub
2. Usar o `bugfix` agent (para bugs) ou seguir o plano da issue (para features)
3. Referenciar a issue no commit: `fixes #42` ou `ref #42`

---

## ⚠️ Regras para o Claude Code

1. **Sempre ler este CLAUDE.md antes de qualquer tarefa**
2. **Sempre seguir TDD** — teste primeiro, implementação depois
3. **Nunca pular fases** — completar a fase atual antes de avançar
4. **Perguntar antes de mudar arquitetura** — se algo da arquitetura parecer errado, discutir antes de alterar
5. **Commits atômicos** — um commit por funcionalidade/correção
6. **Mensagens de commit em inglês** — `feat:`, `fix:`, `test:`, `docs:`, `refactor:`
7. **Não criar código boilerplate desnecessário** — simplicidade > abstração prematura
8. **Documentar decisões** — se tomar uma decisão técnica, criar/atualizar ADR
9. **Branches para bugfixes e features** — criar branch `fix/<nome>` ou `feat/<nome>` antes de implementar. Merge via PR ou fast-forward para main após revisão.

---

## 🔧 asyncpg: Tipos de data/hora

asyncpg **não aceita strings** para parâmetros `TIMESTAMPTZ` ou `DATE`, mesmo com cast SQL (`$1::timestamptz`). Sempre converter antes de passar ao query:

```python
from src.shared.tools import parse_datetime, parse_date

# Em tools que recebem datetime como str do LLM:
parse_datetime(started_at)   # str | None → datetime | None
parse_date(target_date)      # str | None → date | None
```

Tools afetadas (já corrigidas): `log_workout`, `log_body_measurement`, `log_meal`, `create_goal`, `add_milestone`, `log_transaction`, `create_financial_goal`.
