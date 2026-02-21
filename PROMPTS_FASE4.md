# 📋 Life OS — Prompts Sequenciais para Claude Code (Fase 4: Wiring Fixes + Life Purpose Agent)

> Copie e cole cada prompt no Claude Code, **um por vez**, na ordem.
> Espere a conclusão e valide antes de avançar para o próximo.
> **TDD obrigatório**: teste primeiro, implementação depois.

---

## Contexto da Fase 4

A Fase 3 entregou o scaffold correto (factories, registry, supervisor, API) mas com **stubs**.
Três revisões independentes (Cursor, Gemini, Claude Code /arch-review) convergiram nos mesmos problemas:

**BLOCKERs a resolver (Fase 4A):**
1. Fallback silencioso para `create_react_agent` deprecated
2. Sub-agentes nunca registrados (registry retorna stubs)
3. `shared/memory.py` inexistente (sem PostgresSaver)
4. Delegação sem `thread_id`/`RunnableConfig` (contexto perdido)
5. `/api/chat` síncrono bloqueando event loop
6. Sem error handling/timeout na invocação de sub-agentes

**Funcionalidade nova (Fase 4B):**
7. Tools reais do Life Purpose agent (CRUD goals, milestones, reflections)
8. Bootstrap que registra grafos a partir dos YAMLs
9. Testes de integração end-to-end

---

## Fase 4A — Wiring Fixes (Blockers das Arch Reviews)

---

### 0. Remover fallback deprecated + fix async (quick wins)

```
Leia o CLAUDE.md para contexto. Estamos na Fase 4A — corrigindo blockers identificados em 3 arch reviews.

### Fix 1: Remover fallback create_react_agent

Em src/agents/base.py e src/supervisor/graph.py, REMOVER o try/except que faz fallback
para `langgraph.prebuilt.create_react_agent`. Esse import é deprecated e proibido pelo CLAUDE.md.

Substituir por import direto:
```python
from langchain.agents import create_agent
```

Se `langchain.agents.create_agent` não existir na versão instalada, o erro deve ser
explícito (ImportError não capturado) — não silencioso.

### Fix 2: Converter /api/chat para async

Em src/api/main.py, converter o endpoint `chat` de `def` para `async def`.
O `supervisor.invoke()` deve ser trocado por `supervisor.ainvoke()` (se disponível)
ou rodado em executor para não bloquear o event loop.

Verificar: o `health` e `list_agents` endpoints são leitura simples — podem continuar `def`.

### Fix 3: Atualizar testes afetados

Atualizar tests/unit/test_supervisor.py para não depender de `_create_agent` como alias.
Atualizar tests/unit/test_api.py se a assinatura do chat endpoint mudou.

Rodar: uv run pytest tests/unit/ -v
Todos devem passar.

Commit: git add -A && git commit -m "fix: remove deprecated fallback, async chat endpoint"
```

---

### 1. shared/memory.py — PostgresSaver + checkpointer (TDD)

```
Leia o CLAUDE.md para contexto. Estamos implementando persistência de estado.

### RED — Testes primeiro

Crie tests/unit/test_memory.py:

- test_get_checkpointer_returns_postgres_saver:
    Dado uma connection string válida (mockada)
    Quando get_checkpointer(conn_string) é chamado
    Então retorna uma instância de PostgresSaver (ou AsyncPostgresSaver)

- test_get_checkpointer_with_memory_saver_for_tests:
    Quando get_checkpointer(None) é chamado (sem conn_string)
    Então retorna InMemorySaver (fallback para testes)

- test_get_memory_store_returns_store:
    Verifica que get_memory_store() retorna um objeto de store para long-term memory
    (pode ser mock por agora — Store será detalhado na Fase 6)

Execute — devem FALHAR.

### GREEN — Implementação

Crie src/shared/memory.py:

```python
"""LangGraph persistence — checkpointer and memory store."""
from __future__ import annotations

from typing import Any


def get_checkpointer(conn_string: str | None = None) -> Any:
    """Create a LangGraph checkpointer.
    
    Args:
        conn_string: PostgreSQL connection string. If None, returns InMemorySaver.
    
    Returns:
        PostgresSaver for production, InMemorySaver for tests/development.
    """
    if conn_string is None:
        from langgraph.checkpoint.memory import InMemorySaver
        return InMemorySaver()
    
    from langgraph.checkpoint.postgres import PostgresSaver
    return PostgresSaver.from_conn_string(conn_string)
```

NOTA sobre PostgresSaver: ele precisa de `setup()` chamado uma vez para criar
as tabelas de checkpoint. Adicionar um `setup_checkpointer(checkpointer)` que
chama `checkpointer.setup()` se for PostgresSaver.

Execute testes — devem PASSAR.

Commit: git add -A && git commit -m "feat: add shared/memory.py with PostgresSaver"
```

---

### 2. Bootstrap de agentes — ToolRef resolver + register_graph (TDD)

```
Leia o CLAUDE.md para contexto. Este é o blocker mais importante:
o AgentRegistry.discover() carrega configs mas NINGUÉM chama register_graph().
Resultado: todos os sub-agentes retornam "not implemented yet".

Precisamos de um bootstrap que:
1. Para cada AgentConfig em configs/agents/*.yaml:
   a. Carrega o model via get_model(config.model)
   b. Resolve cada ToolRef (config.tools) via importlib
   c. Carrega o system_prompt do prompt_file
   d. Chama create_agent_from_config(model, tools, prompt)
   e. Chama registry.register_graph(name, graph)

### RED — Testes primeiro

Crie tests/unit/test_bootstrap.py:

- test_resolve_tool_ref_imports_function:
    Dado ToolRef(name="create_goal", module="src.agents.life_purpose.tools")
    E um módulo mock com uma função `create_goal`
    Quando resolve_tool_ref(ref) é chamado
    Então retorna a função importada

- test_resolve_tool_ref_missing_module_raises:
    Dado ToolRef com module inexistente
    → ImportError com mensagem clara

- test_resolve_tool_ref_missing_function_raises:
    Dado ToolRef com name inexistente no módulo
    → AttributeError com mensagem clara

- test_bootstrap_agent_registers_graph:
    Dado um AgentConfig válido com tools=[] (sem tools por enquanto)
    E um registry
    Quando bootstrap_agent(config, registry) é chamado
    Então registry._graphs[config.name] não é None

- test_bootstrap_all_agents_registers_all:
    Dado configs_dir com 2 YAMLs válidos (tools=[] para simplificar)
    Quando bootstrap_all_agents(registry) é chamado
    Então ambos agents estão registrados (nenhum retorna "not implemented")

- test_bootstrap_agent_with_tools:
    Dado um AgentConfig com tools=[ToolRef(name="my_tool", module="tests.fixtures.fake_tools")]
    E um módulo tests/fixtures/fake_tools.py com uma @tool `my_tool`
    Quando bootstrap_agent(config, registry) é chamado
    Então o agent é criado com a tool carregada

- test_bootstrap_agent_bad_yaml_skips_gracefully:
    Dado um YAML malformado entre 2 válidos
    Quando bootstrap_all_agents(registry) é chamado
    Então 2 agents registrados, 1 logado como erro (não crash)

Execute — devem FALHAR.

### GREEN — Implementação

Crie src/agents/bootstrap.py:

```python
"""Bootstrap — resolve ToolRefs, build agents, register graphs."""
from __future__ import annotations

import importlib
import logging
from typing import Any

from src.agents.base import create_agent_from_config
from src.agents.registry import AgentRegistry
from src.shared.config_loader import AgentConfig, ToolRef, load_agent_config
from src.shared.models import get_model

logger = logging.getLogger(__name__)


def resolve_tool_ref(ref: ToolRef) -> Any:
    """Import a tool function from a ToolRef (module + name)."""
    module = importlib.import_module(ref.module)
    tool_fn = getattr(module, ref.name)
    return tool_fn


def bootstrap_agent(
    config: AgentConfig,
    registry: AgentRegistry,
    checkpointer: Any = None,
) -> None:
    """Build an agent from config and register it."""
    model = get_model(config.model.model_dump())
    
    tools = []
    for ref in config.tools:
        try:
            tools.append(resolve_tool_ref(ref))
        except (ImportError, AttributeError) as e:
            logger.warning("Skipping tool %s.%s: %s", ref.module, ref.name, e)
    
    prompt = ""
    try:
        from pathlib import Path
        prompt = Path(config.prompt_file).read_text()
    except FileNotFoundError:
        logger.warning("Prompt file not found: %s", config.prompt_file)
    
    graph = create_agent_from_config(model, tools, prompt, checkpointer)
    registry.register_graph(config.name, graph)


def bootstrap_all_agents(
    registry: AgentRegistry,
    checkpointer: Any = None,
) -> list[str]:
    """Bootstrap all discovered agents. Returns list of successfully registered names."""
    registered = []
    for name in registry.list_agents():
        config = registry._configs[name]
        try:
            bootstrap_agent(config, registry, checkpointer)
            registered.append(name)
        except Exception:
            logger.exception("Failed to bootstrap agent '%s'", name)
    return registered
```

IMPORTANTE: Por agora, os módulos de tools (src.agents.life_purpose.tools etc.) 
NÃO EXISTEM ainda. O bootstrap deve funcionar com tools=[] sem falhar.
Os testes devem usar mocks ou um módulo fake de testes.

Crie tests/fixtures/__init__.py e tests/fixtures/fake_tools.py:
```python
"""Fake tools for testing bootstrap."""
from langchain_core.tools import tool

@tool
def my_tool(query: str) -> str:
    """A fake tool for testing."""
    return f"fake result: {query}"
```

Execute testes — devem PASSAR.

Commit: git add -A && git commit -m "feat: add agent bootstrap with ToolRef resolver"
```

---

### 3. Propagação de thread_id + error handling na delegação (TDD)

```
Leia o CLAUDE.md para contexto. Duas coisas a resolver:

1. registry.make_tool() → _invoke() não passa thread_id/config ao sub-agente
2. Se graph.invoke() falhar, a exceção derruba a request inteira

### RED — Testes primeiro

Adicione testes em tests/unit/test_registry.py:

- test_make_tool_passes_config_to_graph:
    Dado um graph mockado registrado no registry
    Quando tool.invoke({"query": "test"}, config={"configurable": {"thread_id": "t1"}})
    Então graph.invoke() foi chamado com config contendo thread_id
    (O thread do sub-agente deve ser derivado: f"{parent_thread_id}:{agent_name}")

- test_make_tool_handles_graph_error:
    Dado um graph mockado que levanta RuntimeError
    Quando tool.invoke({"query": "test"})
    Então retorna string com erro (NÃO levanta exceção)
    E a string contém o nome do agente e a mensagem de erro

- test_make_tool_handles_empty_messages:
    Dado um graph que retorna {"messages": []}
    Quando tool.invoke(...)
    Então retorna string vazia ou mensagem padrão (não crash)

- test_make_tool_handles_tool_calls_only_response:
    Dado um graph que retorna AIMessage com tool_calls mas content=""
    Quando tool.invoke(...)
    Então retorna algo útil (não string vazia)

Execute — devem FALHAR.

### GREEN — Implementação

Atualize src/agents/registry.py:

No método make_tool(), a closure _invoke deve:

1. Aceitar **kwargs para receber config do LangGraph
2. Derivar um sub-thread: f"{parent_thread_id}:{agent_name}"
3. Passar config={"configurable": {"thread_id": sub_thread_id}} ao graph.invoke()
4. Envolver graph.invoke() em try/except
5. Em caso de erro, retornar f"Error in agent '{name}': {str(e)}"
6. Tratar AIMessage com tool_calls sem content

```python
def _invoke(query: str, **kwargs) -> str:
    if graph is None:
        return f"Agent '{name}' is not implemented yet."
    
    # Derive sub-agent thread_id
    config = kwargs.get("config", {})
    parent_thread = config.get("configurable", {}).get("thread_id", "default")
    sub_thread = f"{parent_thread}:{name}"
    
    try:
        result = graph.invoke(
            {"messages": [{"role": "user", "content": query}]},
            config={"configurable": {"thread_id": sub_thread}},
        )
        messages = result.get("messages", [])
        if not messages:
            return ""
        last = messages[-1]
        # Handle AIMessage with tool_calls but empty content
        content = getattr(last, "content", "")
        if not content and hasattr(last, "tool_calls") and last.tool_calls:
            return f"Agent '{name}' executed tools but returned no text response."
        return content or str(last)
    except Exception as e:
        logger.error("Agent '%s' failed: %s", name, e)
        return f"Error in agent '{name}': {str(e)}"
```

Execute testes — devem PASSAR.

Commit: git add -A && git commit -m "fix: propagate thread_id and add error handling in agent delegation"
```

---

### 4. Integrar bootstrap + checkpointer no FastAPI lifespan (TDD)

```
Leia o CLAUDE.md. Agora temos todas as peças — vamos conectá-las.

### RED — Testes primeiro

Atualize tests/unit/test_api.py:

- test_lifespan_bootstraps_agents:
    Verifica que após o lifespan, _registry tem agents registrados (não stubs)
    (Mock o create_agent e get_model para não precisar de LLM real)

- test_chat_endpoint_uses_checkpointer:
    Verifica que o supervisor foi criado com checkpointer (InMemorySaver no mínimo)

- test_chat_endpoint_returns_async:
    POST /api/chat deve funcionar sem bloquear
    (Verificar que é async — mock supervisor.ainvoke)

Execute — devem FALHAR.

### GREEN — Implementação

Atualize src/api/main.py:

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    global _registry, _supervisor
    settings = get_settings()
    await init_pool(settings.DATABASE_URI)

    # 1. Build registry (discover configs)
    _registry = _build_registry()
    
    # 2. Get checkpointer
    from src.shared.memory import get_checkpointer
    checkpointer = get_checkpointer(
        settings.DATABASE_URI if settings.APP_ENV != "test" else None
    )
    # Setup checkpoint tables if PostgresSaver
    if hasattr(checkpointer, "setup"):
        checkpointer.setup()
    
    # 3. Bootstrap all agents (resolve tools, build graphs, register)
    from src.agents.bootstrap import bootstrap_all_agents
    registered = bootstrap_all_agents(_registry, checkpointer=None)  
    # Sub-agents sem checkpointer individual por enquanto
    # (checkpointer no supervisor é suficiente para MVP)
    logger.info("Bootstrapped agents: %s", registered)
    
    # 4. Build supervisor WITH checkpointer
    from src.supervisor.graph import build_supervisor
    _supervisor = build_supervisor(_registry, SUPERVISOR_CONFIG, checkpointer=checkpointer)

    yield
    await close_pool()
```

O endpoint chat:
```python
@app.post("/api/chat")
async def chat(request: ChatRequest):
    supervisor = _get_supervisor()
    if supervisor is None:
        raise HTTPException(503, "Supervisor not ready")
    
    result = await supervisor.ainvoke(
        {"messages": [{"role": "user", "content": request.message}]},
        config={"configurable": {"thread_id": request.thread_id}},
    )
    messages = result.get("messages", [])
    reply = messages[-1].content if messages else ""
    return {"reply": reply, "thread_id": request.thread_id}
```

NOTA: Se `ainvoke` não existir na versão do create_agent, usar:
```python
import asyncio
result = await asyncio.to_thread(
    supervisor.invoke,
    {"messages": [...]},
    config={...},
)
```

Execute testes — devem PASSAR.

Commit: git add -A && git commit -m "feat: integrate bootstrap + checkpointer in FastAPI lifespan"
```

---

## Fase 4B — Life Purpose Agent Completo

---

### 5. Life Purpose tools — database operations (TDD)

```
Leia o CLAUDE.md e o schema em migrations/002_life_purpose_tables.sql.

Implemente as tools do agente Life Purpose com acesso real ao banco.
Estas são @tool functions que o agente chama para CRUD de goals, milestones, reflections.

### RED — Testes primeiro

Crie tests/unit/test_life_purpose_tools.py:

Use mocks para o database pool (não precisa de Postgres real para unit tests).

- test_create_goal_inserts_and_returns_id:
    Dado título, life_area_id, goal_type
    Quando create_goal(...) é chamado
    Então executa INSERT na tabela goals e retorna UUID + mensagem de confirmação

- test_list_goals_returns_active:
    Dado 3 goals no banco (2 active, 1 completed)
    Quando list_goals() é chamado
    Então retorna apenas os 2 ativos com título, tipo, progresso

- test_update_goal_progress:
    Dado goal_id e progress_pct=50
    Quando update_goal_progress(goal_id, 50) é chamado
    Então executa UPDATE na tabela goals

- test_add_milestone_inserts:
    Dado goal_id e título
    Quando add_milestone(goal_id, title) é chamado
    Então executa INSERT na tabela milestones

- test_complete_milestone_sets_completed:
    Dado milestone_id
    Quando complete_milestone(milestone_id) é chamado
    Então marca is_completed=TRUE e completed_at=NOW()

- test_create_reflection_inserts:
    Dado content, mood_score, goal_id opcional
    Quando create_reflection(content, mood_score) é chamado
    Então executa INSERT na tabela reflections

- test_search_reflections_by_keyword:
    Dado 3 reflections no banco
    Quando search_reflections("procrastinação") é chamado
    Então retorna reflections que contêm a keyword (ILIKE)
    (Busca semântica com embedding será Fase 6 — por agora, text search)

- test_get_life_dashboard_returns_summary:
    Quando get_life_dashboard() é chamado
    Então retorna: contagem de metas por status, milestones pendentes, última reflexão

Execute — devem FALHAR.

### GREEN — Implementação

Crie src/agents/life_purpose/tools.py:

```python
"""Life Purpose agent tools — CRUD for goals, milestones, reflections."""
from __future__ import annotations

import logging
from typing import Any

from langchain_core.tools import tool

from src.shared.database import get_pool

logger = logging.getLogger(__name__)

# Default user_id (single-tenant — Douglas)
# Em produção, virá do contexto da conversa
DEFAULT_USER_ID = "uuid-do-seed"  # Pegar do 006_seed_data.sql


@tool
async def create_goal(
    title: str,
    goal_type: str = "medium_term",
    life_area_name: str | None = None,
    description: str | None = None,
    target_date: str | None = None,
) -> str:
    """Create a new life goal. Use after user confirms title and type.
    
    Args:
        title: Goal title (required, confirmed by user)
        goal_type: short_term, medium_term, or long_term
        life_area_name: Name of life area (Carreira, Saúde, etc.)
        description: Optional description
        target_date: Optional target date (YYYY-MM-DD)
    """
    pool = get_pool()
    
    life_area_id = None
    if life_area_name:
        row = await pool.fetchrow(
            "SELECT id FROM life_areas WHERE user_id = $1 AND name ILIKE $2",
            DEFAULT_USER_ID, life_area_name,
        )
        if row:
            life_area_id = row["id"]
    
    row = await pool.fetchrow(
        """INSERT INTO goals (user_id, life_area_id, title, description, goal_type, target_date)
           VALUES ($1, $2, $3, $4, $5, $6::date)
           RETURNING id, title""",
        DEFAULT_USER_ID, life_area_id, title, description, goal_type, target_date,
    )
    return f"Meta criada: '{row['title']}' (ID: {row['id']})"


@tool
async def list_goals(status: str = "active") -> str:
    """List goals filtered by status. Returns formatted list."""
    pool = get_pool()
    rows = await pool.fetch(
        """SELECT g.title, g.goal_type, g.status, g.progress_pct, la.name AS area
           FROM goals g
           LEFT JOIN life_areas la ON g.life_area_id = la.id
           WHERE g.user_id = $1 AND g.status = $2 AND g.is_active = TRUE
           ORDER BY g.created_at DESC""",
        DEFAULT_USER_ID, status,
    )
    if not rows:
        return f"Nenhuma meta com status '{status}'."
    lines = [f"- {r['title']} ({r['area'] or 'Sem área'}) — {r['progress_pct']:.0f}% — {r['goal_type']}" for r in rows]
    return f"Metas ({status}):\n" + "\n".join(lines)
```

Implementar também: update_goal_progress, add_milestone, complete_milestone,
create_reflection, search_reflections, get_life_dashboard.

Cada tool deve:
- Ser decorada com @tool
- Ter docstring descritiva (o LLM usa isso para decidir quando chamar)
- Usar async (asyncpg é async)
- Usar get_pool() para acessar o banco
- Retornar strings formatadas (não dicts — o agente precisa de texto)
- Tratar erros com mensagens claras

Execute testes — devem PASSAR.

Commit: git add -A && git commit -m "feat: Life Purpose tools with database CRUD"
```

---

### 6. Life Purpose graph.py — montar o agente completo

```
Leia o CLAUDE.md. Agora que as tools existem, crie o graph.py do Life Purpose.

Crie src/agents/life_purpose/graph.py:

```python
"""Life Purpose agent graph."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain.agents import create_agent

from src.agents.life_purpose.tools import (
    create_goal,
    list_goals,
    update_goal_progress,
    add_milestone,
    complete_milestone,
    create_reflection,
    search_reflections,
    get_life_dashboard,
)
from src.shared.models import get_model


def build_life_purpose_agent(model_config: dict, checkpointer: Any = None) -> Any:
    """Build the Life Purpose agent."""
    model = get_model(model_config)
    prompt = Path("prompts/life_purpose.md").read_text()
    
    tools = [
        create_goal,
        list_goals,
        update_goal_progress,
        add_milestone,
        complete_milestone,
        create_reflection,
        search_reflections,
        get_life_dashboard,
    ]
    
    return create_agent(
        model=model,
        tools=tools,
        system_prompt=prompt,
        checkpointer=checkpointer,
    )
```

NOTA: Este arquivo é OPCIONAL — o bootstrap em agents/bootstrap.py já resolve
tools via ToolRef e cria o agente automaticamente. Este graph.py serve como
alternativa para builds manuais/testes.

Atualize src/agents/life_purpose/__init__.py para exportar:
```python
from src.agents.life_purpose.graph import build_life_purpose_agent
```

Crie tests/unit/test_life_purpose_graph.py:
- test_build_life_purpose_agent_creates_graph:
    Com model mockado, verifica que create_agent é chamado com 8 tools

Commit: git add -A && git commit -m "feat: Life Purpose agent graph with all tools"
```

---

### 7. Testes de integração (requer Docker + banco)

```
Estes testes rodam contra o banco real. Requer: make up && make db-migrate.

Crie tests/integration/test_life_purpose_integration.py:

Marque TODOS os testes com @pytest.mark.integration.

### Setup fixture
- Fixture que conecta ao banco de teste e limpa tabelas relevantes antes de cada teste
- Use o user_id do seed (006_seed_data.sql)

### Testes de tools contra banco real

- test_create_goal_persists_in_db:
    Chama create_goal("Aprender piano", "long_term", "Aprendizado")
    Verifica que SELECT goals WHERE title = 'Aprender piano' retorna 1 row

- test_list_goals_returns_created:
    Insere 2 goals diretamente no banco
    Chama list_goals() → retorna string com os 2 títulos

- test_add_milestone_to_goal:
    Cria goal, depois add_milestone(goal_id, "Fazer primeira aula")
    Verifica que milestones tem 1 row associada ao goal

- test_complete_milestone_sets_timestamp:
    Cria goal + milestone, depois complete_milestone(milestone_id)
    Verifica is_completed=TRUE e completed_at IS NOT NULL

- test_create_reflection_with_mood:
    Chama create_reflection("Hoje percebi que...", mood_score=7)
    Verifica que reflections tem 1 row com mood_score=7

- test_get_life_dashboard_format:
    Insere goals variados, chama get_life_dashboard()
    Verifica que retorno contém contagem de metas

Para rodar: make test-int
(ou: uv run pytest tests/integration/ -v --timeout=60 -m integration)

Commit: git add -A && git commit -m "test: Life Purpose integration tests against real DB"
```

---

### 8. Smoke test end-to-end

```
Este é o teste de fumaça da Fase 4. Execute na sequência:

1. make up (subir postgres e redis)
2. make db-migrate (rodar migrations)
3. make install-dev (atualizar deps se necessário)
4. make test-unit (rodar todos os unit tests — TODOS devem passar)

Reporte resultados.

5. make test-int (rodar integration tests — requer banco ativo)

Reporte resultados.

6. Teste manual da API:
   
   # Terminal 1: subir API
   uv run uvicorn src.api.main:app --port 8000
   
   # Terminal 2: testar
   curl http://localhost:8000/health
   curl http://localhost:8000/api/agents
   
   # Testar chat (requer ANTHROPIC_API_KEY válida no .env)
   curl -X POST http://localhost:8000/api/chat \
     -H "Content-Type: application/json" \
     -d '{"message": "Quais são minhas metas?", "thread_id": "test-manual-1"}'

   Reporte as respostas.

Se algum teste falhar, corrija e re-execute.

Commit: git add -A && git commit -m "test: Phase 4 smoke test passed"
```

---

### 9. Checklist final + Tag

```
Leia todos os arquivos criados/modificados na Fase 4 e gere um relatório.

### Blockers resolvidos (das arch reviews):
- [ ] Fallback create_react_agent REMOVIDO (import direto de create_agent)
- [ ] Sub-agentes registrados via bootstrap (não mais stubs)
- [ ] shared/memory.py implementado com PostgresSaver
- [ ] thread_id propagado na delegação supervisor → sub-agente
- [ ] /api/chat é async
- [ ] Error handling em _invoke (exceções não derrubam request)

### Funcionalidade nova:
- [ ] 8 tools do Life Purpose implementadas (create_goal, list_goals, etc.)
- [ ] Tools acessam banco real via asyncpg pool
- [ ] Life Purpose graph.py montado
- [ ] Bootstrap integrado no FastAPI lifespan
- [ ] Checkpointer passado ao supervisor

### Testes:
- [ ] Todos unit tests passando
- [ ] Integration tests passando (contra banco real)
- [ ] Smoke test manual da API OK

### Consistência:
- [ ] Nenhum import de langgraph.prebuilt no código (exceto checkpoint/memory)
- [ ] Nenhum import direto de ChatAnthropic/ChatOpenAI
- [ ] Tools nos YAMLs batem com as funções em tools.py
- [ ] DEFAULT_USER_ID bate com o seed data

Liste qualquer inconsistência para corrigirmos.

Ao final:
git add -A && git commit -m "feat: complete Phase 4 — Life Purpose agent + wiring fixes"
git tag v0.4.0-phase4-life-purpose
```

---

## 🔍 REVISÃO 3: Functional Review (após completar Fase 4)

> **CHECKPOINT OBRIGATÓRIO** — Rode `/arch-review` no Claude Code para validar
> que os blockers das revisões anteriores foram resolvidos.
>
> Foco da revisão:
> - Sub-agentes registrados e funcionais (não stubs)?
> - Checkpointer ativo no supervisor?
> - thread_id propagado na delegação?
> - Tools acessam banco corretamente?
> - Error handling funciona?

---

## ✅ Fase 4 Completa!

Quando tudo estiver ✅ (incluindo functional review), avance para:
**Fase 5 — Frontend (Next.js + assistant-ui + streaming)**

Entregáveis da Fase 4:
- Todos os blockers das 3 arch reviews resolvidos
- Agent bootstrap com ToolRef resolver
- PostgresSaver como checkpointer
- Life Purpose com 8 tools reais (CRUD goals, milestones, reflections)
- Propagação de thread_id na delegação
- Error handling na invocação de sub-agentes
- Testes unitários + integração
