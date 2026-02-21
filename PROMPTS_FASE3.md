# 📋 Life OS — Prompts Sequenciais para Claude Code (Fase 3: Backend Core)

> Copie e cole cada prompt no Claude Code, **um por vez**, na ordem.
> Espere a conclusão e valide antes de avançar para o próximo.
> **TDD obrigatório**: teste primeiro, implementação depois.

---

## ⚠️ ANTES DE COMEÇAR: Atualização de API

A Fase 3 usa **LangChain 1.0+** (lançado em out/2025), que mudou APIs significativas:
- `create_react_agent` (langgraph.prebuilt) → `create_agent` (langchain.agents)
- `langgraph.prebuilt` inteiro foi deprecado → funcionalidades movidas para `langchain.agents`
- Novo sistema de `middleware` para HITL, error handling, summarization
- `langchain` 1.x já inclui `langgraph` 1.x como dependência

O Prompt 0 abaixo atualiza CLAUDE.md e pyproject.toml para refletir isso.

---

## 0. Atualização de API (LangChain 1.0 migration)

```
CONTEXTO CRÍTICO — Leia antes de executar:

LangChain 1.0 foi lançado em outubro 2025. A API principal mudou:
- `create_react_agent` de `langgraph.prebuilt` está DEPRECATED
- Substituído por `create_agent` de `langchain.agents`
- Novo sistema de Middleware (HITL, error handling, etc.)
- `langchain >= 1.0` já inclui `langgraph >= 1.0` como dependência
- `langgraph.prebuilt` inteiro movido para `langchain.agents`
- Model identifier strings: "anthropic:claude-sonnet-4-5-20250929"

Documentação oficial:
- Agents: https://docs.langchain.com/oss/python/langchain/agents
- Supervisor tutorial: https://docs.langchain.com/oss/python/langchain/supervisor
- Middleware: https://docs.langchain.com/oss/python/langchain/middleware/overview

Execute as seguintes atualizações:

### 1. Atualizar CLAUDE.md

No CLAUDE.md, faça estas mudanças cirúrgicas (NÃO reescreva o arquivo inteiro):

a) Na seção "Visão Geral", trocar:
   "construído com LangGraph + LangChain (Python)"
   → "construído com LangChain 1.x / LangGraph 1.x (Python)"

b) No padrão obrigatório 1, trocar:
   "O supervisor é um agente LangGraph que usa `create_react_agent`"
   → "O supervisor é um agente que usa `create_agent` (de `langchain.agents`). Cada agente especializado é wrappado como `@tool` do supervisor."

c) No padrão obrigatório 2, atualizar o exemplo de código:
   ```python
   from langchain.chat_models import init_chat_model
   model = init_chat_model("anthropic:claude-sonnet-4-5-20250929")
   ```

d) Adicionar padrão obrigatório 7:
   "**Middleware para cross-cutting concerns** — Usar o sistema de middleware do LangChain 1.x para HITL (`HumanInTheLoopMiddleware`), error handling (`@wrap_tool_call`), e summarization. NÃO reimplementar esses patterns manualmente."

e) Nos anti-patterns, adicionar:
   - ❌ Importar de `langgraph.prebuilt` (deprecated — usar `langchain.agents`)
   - ❌ Usar `create_react_agent` (deprecated — usar `create_agent`)

f) Na seção Stack Técnica / Backend, atualizar:
   - **LangChain >= 1.0** — Framework de agentes com create_agent, middleware, tools
   - **LangGraph >= 1.0** — Runtime de grafos (incluído via langchain)

g) Na seção "Padrões de teste LangGraph", atualizar os exemplos:
   - Trocar `create_react_agent` → `create_agent`
   - Trocar `from langgraph.prebuilt import create_react_agent` → `from langchain.agents import create_agent`
   - No component test, trocar `agent.compile(checkpointer=...)` → `create_agent(..., checkpointer=...)`

h) Na seção "Fases do Projeto", marcar Fase 2 como concluída e Fase 3 como ativa:
   - [x] **Fase 2** — Infra (Docker Compose, migrations, health checks) ✅ v0.2.0
   - [ ] **Fase 3** — Backend core ← ESTAMOS AQUI

### 2. Atualizar pyproject.toml

Substituir a seção de dependências LangGraph/LangChain por:
```toml
dependencies = [
    # LangChain 1.x (inclui LangGraph 1.x como dependência)
    "langchain>=1.0",
    "langchain-anthropic>=0.3",
    "langchain-openai>=0.3",
    "langgraph-checkpoint-postgres>=2.0",

    # Database — PostgreSQL (sync + async)
    "psycopg[binary]>=3.2",
    "asyncpg>=0.30",

    # Cache / pub-sub — LangGraph streaming
    "redis>=5.0",

    # API
    "fastapi>=0.115",
    "uvicorn>=0.32",

    # Config e validação
    "pydantic>=2.10",
    "pydantic-settings>=2.7",
    "python-dotenv>=1.0",
    "pyyaml>=6.0",
]
```

Remover `"langgraph>=0.4"` e `"langchain>=0.3"` (substituídos por `"langchain>=1.0"`).
Atualizar version para "0.3.0".

### 3. Atualizar ADR-001

Em docs/adr/001-supervisor-agents-as-tools.md:
- Atualizar referências de `create_react_agent` para `create_agent`
- Atualizar imports nos exemplos de código
- Adicionar nota: "Atualizado em 2026-02 para refletir LangChain 1.0 (create_agent substitui create_react_agent)"
- Manter a decisão inalterada (agents-as-tools é agora o padrão oficial da LangChain)

### 4. Atualizar ADR-003

Em docs/adr/003-provider-agnostic-init-chat-model.md:
- Atualizar o model identifier string para formato novo: "anthropic:claude-sonnet-4-5-20250929"
- `init_chat_model` continua em `langchain.chat_models` (sem mudança de path)

### 5. Atualizar configs/agents/*.yaml e configs/supervisor.yaml

Atualizar o model name em todos os 5 YAMLs:
```yaml
model:
  name: "claude-sonnet-4-5-20250929"
  provider: "anthropic"
```

NÃO altere nenhum outro campo (tools, prompts, etc.).

Commit: git add -A && git commit -m "refactor: migrate to LangChain 1.0 API (create_agent, middleware)"
```

---

## 1. Estrutura de diretórios + __init__.py

```
Crie a estrutura de diretórios Python do backend conforme definido no CLAUDE.md.

Crie APENAS os diretórios e __init__.py (NÃO crie implementações ainda):

src/__init__.py
src/agents/__init__.py
src/agents/base.py              (vazio, apenas docstring: "Agent factory — create_agent_from_config()")
src/agents/registry.py          (vazio, apenas docstring: "AgentRegistry — autodiscovery de agents via YAML")
src/agents/life_purpose/__init__.py
src/agents/life_purpose/graph.py  (vazio, docstring)
src/agents/life_purpose/tools.py  (vazio, docstring)
src/agents/health_fitness/__init__.py
src/agents/health_fitness/graph.py (vazio, docstring)
src/agents/health_fitness/tools.py (vazio, docstring)
src/agents/finance/__init__.py
src/agents/finance/graph.py      (vazio, docstring)
src/agents/finance/tools.py      (vazio, docstring)
src/agents/teaching/__init__.py
src/agents/teaching/graph.py     (vazio, docstring)
src/agents/teaching/tools.py     (vazio, docstring)
src/supervisor/__init__.py
src/supervisor/graph.py          (vazio, docstring)
src/shared/__init__.py
src/shared/models.py             (vazio, docstring: "Model factory — init_chat_model wrapper")
src/shared/memory.py             (vazio, docstring: "PostgresSaver + checkpointer setup")
src/shared/database.py           (vazio, docstring: "Connection pool management")
src/shared/config.py             (vazio, docstring: "Pydantic Settings — carrega .env")
src/api/__init__.py
src/api/main.py                  (vazio, docstring: "FastAPI application")

Crie também:
tests/__init__.py
tests/conftest.py                (vazio, apenas docstring: "Shared test fixtures")
tests/unit/__init__.py
tests/unit/test_placeholder.py   (um test simples: assert True, para validar que pytest roda)
tests/integration/__init__.py

Após criar, execute: pytest tests/unit/test_placeholder.py -v
Deve passar com 1 test.

Commit: git add -A && git commit -m "feat: scaffold backend directory structure"
```

---

## 2. Settings + Database pool (TDD)

```
Leia o CLAUDE.md para contexto. Estamos na Fase 3 — Backend Core.

Implemente o módulo de configuração e conexão ao banco, seguindo TDD.

### PASSO 1 — RED: Escreva os testes primeiro

Crie tests/unit/test_config.py:
- test_settings_loads_from_env: Verifica que Settings carrega DATABASE_URI, REDIS_URI, ANTHROPIC_API_KEY do ambiente
- test_settings_defaults: Verifica valores default (APP_ENV="development", LOG_LEVEL="DEBUG")
- test_settings_requires_database_uri: Verifica que falha sem DATABASE_URI
- test_database_uri_format: Verifica que DATABASE_URI começa com "postgresql://"

Crie tests/unit/test_database.py:
- test_get_async_pool_returns_pool: Verifica que get_async_pool() retorna um asyncpg pool (mock)
- test_get_sync_connection_params: Verifica que get_sync_connection_string() retorna string válida
- test_get_checkpointer_returns_postgres_saver: Verifica que cria PostgresSaver

Execute os testes — devem FALHAR (RED).

### PASSO 2 — GREEN: Implemente o mínimo

Crie src/shared/config.py:
```python
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    # Database
    DATABASE_URI: str
    REDIS_URI: str = "redis://localhost:6379/0"

    # LLM Providers
    ANTHROPIC_API_KEY: str = ""
    OPENAI_API_KEY: str = ""
    OLLAMA_BASE_URL: str = "http://host.docker.internal:11434"

    # App
    APP_ENV: str = "development"
    LOG_LEVEL: str = "DEBUG"

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}

def get_settings() -> Settings:
    return Settings()
```

Crie src/shared/database.py:
- get_async_pool(settings) → asyncpg.Pool (lazy, singleton via módulo)
- get_sync_connection_string(settings) → str (para PostgresSaver)
- get_checkpointer(settings) → PostgresSaver (from langgraph.checkpoint.postgres)

Use type hints em todas as funções públicas.
A conexão do PostgresSaver PRECISA usar autocommit=True e pipeline_size=10.

Execute testes — devem PASSAR (GREEN).

### PASSO 3 — REFACTOR se necessário

Commit: git add -A && git commit -m "feat: add Settings and database connection management"
```

---

## 3. Model Factory (TDD)

```
Implemente a model factory provider-agnostic, seguindo TDD.

### RED — Testes primeiro

Crie tests/unit/test_models.py:

- test_get_model_from_config_anthropic: 
    Dado config {"name": "claude-sonnet-4-5-20250929", "provider": "anthropic", "temperature": 0.3}
    Quando get_model(config) é chamado
    Então retorna um BaseChatModel com temperature=0.3

- test_get_model_from_config_openai:
    Dado config {"name": "gpt-4o", "provider": "openai", "temperature": 0.5}
    Quando get_model(config) é chamado
    Então retorna um BaseChatModel

- test_get_model_uses_init_chat_model:
    Verificar (via mock/patch) que init_chat_model é chamado com
    "anthropic:claude-sonnet-4-5-20250929" (formato provider:model)

- test_get_model_invalid_provider_raises:
    Dado provider inválido → deve levantar ValueError

- test_get_model_with_model_string:
    Dado model_string="anthropic:claude-sonnet-4-5-20250929" diretamente
    Quando get_model(model_string=...) é chamado
    Então funciona (atalho sem config dict)

Execute — devem FALHAR.

### GREEN — Implementação

Crie src/shared/models.py:
```python
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

SUPPORTED_PROVIDERS = {"anthropic", "openai", "ollama"}

def get_model(
    config: dict | None = None,
    *,
    model_string: str | None = None,
) -> BaseChatModel:
    """Create a chat model from config dict or model string.
    
    Config dict format: {"name": "model-name", "provider": "anthropic", "temperature": 0.3}
    Model string format: "anthropic:claude-sonnet-4-5-20250929"
    """
    if model_string:
        return init_chat_model(model_string)
    
    if not config:
        raise ValueError("Either config or model_string must be provided")
    
    provider = config.get("provider", "").lower()
    if provider not in SUPPORTED_PROVIDERS:
        raise ValueError(f"Unsupported provider: {provider}. Use: {SUPPORTED_PROVIDERS}")
    
    model_id = f"{provider}:{config['name']}"
    kwargs = {}
    if "temperature" in config:
        kwargs["temperature"] = config["temperature"]
    
    return init_chat_model(model_id, **kwargs)
```

Execute testes — devem PASSAR.

Commit: git add -A && git commit -m "feat: add provider-agnostic model factory"
```

---

## 4. YAML Config Loader (TDD)

```
Implemente o loader de configuração YAML dos agentes, seguindo TDD.

### RED — Testes primeiro

Crie tests/unit/test_config_loader.py:

- test_load_agent_config_from_yaml:
    Dado o arquivo configs/agents/life_purpose.yaml existente no repo
    Quando load_agent_config("life_purpose") é chamado
    Então retorna um AgentConfig com name, display_name, model, tools, prompt_file

- test_load_agent_config_model_section:
    Verificar que config.model é um dict com "name", "provider", "temperature"

- test_load_agent_config_tools_list:
    Verificar que config.tools é uma lista de dicts com "name" e "module"

- test_load_agent_config_nonexistent_raises:
    Dado slug="nonexistent" → FileNotFoundError

- test_load_agent_config_validates_required_fields:
    Dado YAML sem campo "name" → ValidationError

- test_load_supervisor_config:
    Dado configs/supervisor.yaml → carrega corretamente com agent_slugs

- test_load_all_agent_configs:
    Dado o diretório configs/agents/ com 4 YAMLs
    Quando load_all_agent_configs() é chamado
    Então retorna dict com 4 entries (life_purpose, health_fitness, finance, teaching)

- test_load_prompt_from_config:
    Dado config com prompt_file="prompts/life_purpose.md"
    Quando load_prompt(config) é chamado
    Então retorna conteúdo do arquivo markdown como string

Execute — devem FALHAR.

### GREEN — Implementação

Crie src/shared/config_loader.py:
- Definir AgentConfig como Pydantic BaseModel:
  - name: str
  - display_name: str
  - description: str = ""
  - model: dict (name, provider, temperature)
  - prompt_file: str
  - tools: list[dict] (name, module)
- Definir SupervisorConfig como Pydantic BaseModel:
  - name: str
  - model: dict
  - prompt_file: str
  - agent_slugs: list[str]
- load_agent_config(slug: str) → AgentConfig
- load_supervisor_config() → SupervisorConfig
- load_all_agent_configs() → dict[str, AgentConfig]
- load_prompt(config: AgentConfig | SupervisorConfig) → str

Paths base: configs/agents/ e configs/ para supervisor.
Prompts em: prompts/

Execute testes — devem PASSAR.

Commit: git add -A && git commit -m "feat: add YAML config loader with Pydantic validation"
```

---

## 5. Agent Registry (TDD)

```
Implemente o AgentRegistry que descobre agentes automaticamente, seguindo TDD.

### RED — Testes primeiro

Crie tests/unit/test_registry.py:

- test_registry_discovers_agents:
    Quando AgentRegistry é instanciado
    Então descobre 4 agentes dos YAMLs em configs/agents/

- test_registry_get_agent_config:
    registry.get_config("life_purpose") retorna AgentConfig correto

- test_registry_get_nonexistent_raises:
    registry.get_config("nonexistent") levanta KeyError

- test_registry_list_agents:
    registry.list_agents() retorna ["finance", "health_fitness", "life_purpose", "teaching"] (sorted)

- test_registry_get_agent_description:
    registry.get_description("life_purpose") retorna a description do YAML

- test_registry_creates_tool_wrapper:
    registry.create_tool_wrapper("life_purpose") retorna um callable com:
    - __name__ = "life_purpose"
    - docstring = description do YAML
    - Aceita (request: str) → str

- test_registry_get_all_tool_wrappers:
    registry.get_all_tool_wrappers() retorna lista de 4 tool wrappers

Execute — devem FALHAR.

### GREEN — Implementação

Crie src/agents/registry.py:

```python
from src.shared.config_loader import load_all_agent_configs, load_prompt, AgentConfig
from src.shared.models import get_model
from langchain.agents import create_agent
from langchain.tools import tool

class AgentRegistry:
    """Discovers and manages agents from YAML configs."""
    
    def __init__(self):
        self._configs = load_all_agent_configs()
        self._agents = {}  # lazy-loaded compiled agents
    
    def get_config(self, slug: str) -> AgentConfig: ...
    def list_agents(self) -> list[str]: ...
    def get_description(self, slug: str) -> str: ...
    
    def _build_agent(self, slug: str):
        """Build a create_agent instance from config."""
        config = self._configs[slug]
        model = get_model(config.model)
        prompt = load_prompt(config)
        # Tools serão carregados dinamicamente do módulo na Fase 4
        # Por agora, agent sem tools (responde direto)
        agent = create_agent(
            model,
            tools=[],  # placeholder — tools reais na Fase 4
            system_prompt=prompt,
            name=slug,
        )
        return agent
    
    def get_agent(self, slug: str):
        """Get or create compiled agent."""
        if slug not in self._agents:
            self._agents[slug] = self._build_agent(slug)
        return self._agents[slug]
    
    def create_tool_wrapper(self, slug: str) -> callable:
        """Wrap agent as a @tool for the supervisor."""
        config = self._configs[slug]
        description = config.description or f"Delegate to {config.display_name}"
        
        @tool(name=slug, description=description)
        def agent_tool(request: str) -> str:
            agent = self.get_agent(slug)
            result = agent.invoke(
                {"messages": [{"role": "user", "content": request}]}
            )
            return result["messages"][-1].text
        
        return agent_tool
    
    def get_all_tool_wrappers(self) -> list:
        return [self.create_tool_wrapper(slug) for slug in sorted(self._configs)]
```

IMPORTANTE: O _build_agent usa create_agent SEM tools por agora.
Na Fase 4, tools serão carregadas dinamicamente do módulo Python indicado no YAML.

Execute testes — devem PASSAR.

Commit: git add -A && git commit -m "feat: add AgentRegistry with autodiscovery and tool wrappers"
```

---

## 6. Supervisor Graph (TDD)

```
Implemente o Supervisor que orquestra todos os agentes, seguindo TDD.

### RED — Testes primeiro

Crie tests/unit/test_supervisor.py:

- test_create_supervisor_graph:
    Quando create_supervisor_graph() é chamado
    Então retorna um compiled graph (Pregel)

- test_supervisor_has_agent_tools:
    O supervisor deve ter tools com nomes: ["finance", "health_fitness", "life_purpose", "teaching"]

- test_supervisor_loads_prompt:
    O system_prompt do supervisor deve conter "Life OS" (vindo de prompts/supervisor.md)

- test_supervisor_uses_model_from_config:
    O model deve ser criado a partir de configs/supervisor.yaml (via get_model)

Crie tests/integration/test_supervisor_routing.py (marcado com @pytest.mark.integration):

- test_supervisor_routes_health_query:
    NOTA: Este teste requer LLM real — marque com @pytest.mark.skipif para CI.
    Dado mensagem "Preciso de um treino de peito"
    Quando supervisor.invoke(...)
    Então a tool "health_fitness" foi chamada (verificar nos messages)

- test_supervisor_routes_finance_query:
    Dado mensagem "Quanto gastei esse mês?"
    Quando supervisor.invoke(...)
    Então a tool "finance" foi chamada

Execute unit tests — devem FALHAR.
(Integration tests serão executados manualmente depois.)

### GREEN — Implementação

Crie src/supervisor/graph.py:

```python
from langchain.agents import create_agent
from langgraph.checkpoint.memory import InMemorySaver

from src.agents.registry import AgentRegistry
from src.shared.config_loader import load_supervisor_config, load_prompt
from src.shared.models import get_model


def create_supervisor_graph(*, checkpointer=None):
    """Create the supervisor agent that orchestrates all sub-agents.
    
    Args:
        checkpointer: LangGraph checkpointer for state persistence.
                      Use InMemorySaver for tests, PostgresSaver for production.
    """
    config = load_supervisor_config()
    model = get_model(config.model)
    prompt = load_prompt(config)
    
    registry = AgentRegistry()
    tools = registry.get_all_tool_wrappers()
    
    supervisor = create_agent(
        model,
        tools=tools,
        system_prompt=prompt,
        name="supervisor",
    )
    
    return supervisor


# Entry point for langgraph.json
graph = create_supervisor_graph()
```

ATENÇÃO: Não inicializar `graph` no module level em produção
(requer configuração do DB). Para agora, é ok para desenvolvimento.
Na Fase 4, moveremos para lazy init com checkpointer real.

Execute unit tests — devem PASSAR.

Commit: git add -A && git commit -m "feat: add supervisor graph with agent orchestration"
```

---

## 7. FastAPI Endpoints (TDD)

```
Implemente os endpoints básicos da API, seguindo TDD.

### RED — Testes primeiro

Crie tests/unit/test_api.py:
(Use TestClient do FastAPI — não precisa de server real)

- test_health_endpoint:
    GET /health → 200, {"status": "ok"}

- test_list_agents:
    GET /api/agents → 200, lista de 4 agentes com slug, display_name, description

- test_chat_endpoint_creates_response:
    POST /api/chat com {"agent_slug": "life_purpose", "message": "Olá"} 
    → 200, response contém "messages" 
    NOTA: Mock o LLM para unit test (não chamar API real)

- test_chat_endpoint_missing_message:
    POST /api/chat com {} → 422 (validation error)

- test_chat_endpoint_invalid_agent:
    POST /api/chat com {"agent_slug": "nonexistent", "message": "Oi"}
    → 404

Execute — devem FALHAR.

### GREEN — Implementação

Crie src/api/main.py:

```python
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="Life OS API", version="0.3.0")

class ChatRequest(BaseModel):
    agent_slug: str
    message: str
    thread_id: str | None = None

class ChatResponse(BaseModel):
    thread_id: str
    messages: list[dict]

@app.get("/health")
async def health():
    return {"status": "ok"}

@app.get("/api/agents")
async def list_agents():
    from src.agents.registry import AgentRegistry
    registry = AgentRegistry()
    return [
        {
            "slug": slug,
            "display_name": registry.get_config(slug).display_name,
            "description": registry.get_description(slug),
        }
        for slug in registry.list_agents()
    ]

@app.post("/api/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    from src.agents.registry import AgentRegistry
    import uuid
    
    registry = AgentRegistry()
    try:
        agent = registry.get_agent(request.agent_slug)
    except KeyError:
        raise HTTPException(404, f"Agent '{request.agent_slug}' not found")
    
    thread_id = request.thread_id or str(uuid.uuid4())
    result = agent.invoke(
        {"messages": [{"role": "user", "content": request.message}]},
        config={"configurable": {"thread_id": thread_id}},
    )
    
    return ChatResponse(
        thread_id=thread_id,
        messages=[{"role": m.type, "content": m.text} for m in result["messages"]],
    )
```

NOTA: Esta é a versão síncrona simplificada. Streaming (SSE) será adicionado na Fase 5.
Os imports dentro das funções são intencionais para evitar circular imports durante o bootstrap.

Execute testes — devem PASSAR.

Commit: git add -A && git commit -m "feat: add FastAPI endpoints (health, agents, chat)"
```

---

## 8. Makefile targets para backend

```
Atualize o Makefile para incluir targets de desenvolvimento do backend.

Adicione os seguintes targets (não remova os existentes):

##@ Backend
.PHONY: install install-dev run test test-unit test-int lint format

install: ## Instalar dependências de produção
	uv pip install -e .

install-dev: ## Instalar dependências de desenvolvimento
	uv pip install -e ".[dev]"

run: ## Rodar backend em modo desenvolvimento
	uvicorn src.api.main:app --reload --port 8000

test: test-unit ## Rodar todos os testes (unit por default)

test-unit: ## Rodar testes unitários
	pytest tests/unit/ -v --tb=short

test-int: ## Rodar testes de integração (requer Docker + LLM)
	pytest tests/integration/ -v --tb=short -m "not skipif"

lint: ## Verificar código com ruff
	ruff check src/ tests/

format: ## Formatar código com ruff
	ruff format src/ tests/
	ruff check --fix src/ tests/

Atualize o target "setup" para incluir install-dev:
setup: up db-migrate install-dev ## Setup completo (infra + deps + migrate)

Teste: make test-unit (deve rodar os testes e passar)

Commit: git add Makefile && git commit -m "feat: add backend dev targets to Makefile"
```

---

## 9. Teste de integração end-to-end

```
Este é o teste de fumaça da Fase 3. Execute na sequência:

1. make up (subir postgres e redis)
2. make db-migrate (rodar migrations)
3. make install-dev (instalar dependências Python)
4. make test-unit (rodar todos os unit tests)

Reporte o resultado de cada passo.

Se algum teste falhar:
- Corrija o problema
- Re-execute apenas os testes que falharam
- Quando todos passarem, continue

5. Execute manualmente no terminal:
   uvicorn src.api.main:app --port 8000 &
   curl http://localhost:8000/health
   curl http://localhost:8000/api/agents
   kill %1

   Reporte as respostas.

6. make down

Se tudo passou:
git add -A && git commit -m "test: Phase 3 smoke test passed"
```

---

## 10. Checklist final + Tag

```
Leia todos os arquivos criados/modificados na Fase 3 e gere um relatório.

Verifique:
- [ ] CLAUDE.md atualizado para LangChain 1.0 (create_agent, middleware)
- [ ] pyproject.toml com langchain>=1.0, version="0.3.0"
- [ ] ADR-001 e ADR-003 atualizados
- [ ] Configs YAML com model name atualizado
- [ ] src/shared/config.py — Settings com Pydantic
- [ ] src/shared/database.py — Pool + PostgresSaver
- [ ] src/shared/models.py — Model factory (init_chat_model)
- [ ] src/shared/config_loader.py — YAML loader + AgentConfig
- [ ] src/agents/registry.py — AgentRegistry com autodiscovery
- [ ] src/supervisor/graph.py — Supervisor com create_agent
- [ ] src/api/main.py — FastAPI endpoints
- [ ] Todos os unit tests passando
- [ ] Estrutura de diretórios dos 4 agentes criada (stubs)

Consistência:
- [ ] Tools nos YAMLs batem com o que o registry espera
- [ ] Model identifier string consistente em todos os arquivos
- [ ] Imports usam langchain.agents (não langgraph.prebuilt)
- [ ] Nenhum import direto de ChatAnthropic/ChatOpenAI

Liste qualquer inconsistência para corrigirmos.

Ao final, se tudo consistente:
git add -A && git commit -m "feat: complete Phase 3 — Backend Core"
git tag v0.3.0-phase3-backend
```

---

## 🔍 REVISÃO 2: Arch Review (após completar Fase 3)

> **CHECKPOINT OBRIGATÓRIO** — Use o prompt de REVIEW_PROMPTS.md (Revisão 2)
> com uma IA diferente (Gemini/GPT) para validar a arquitetura do supervisor,
> registry e model factory ANTES de avançar para a Fase 4.
>
> Correções identificadas devem ser aplicadas antes de criar a tag v0.3.0.

---

## ✅ Fase 3 Completa!

Quando tudo estiver ✅ (incluindo arch review), avance para:
**Fase 4 — Primeiro agente completo (Life Purpose) com TDD**

Entregáveis da Fase 3:
- Model factory provider-agnostic
- YAML config loader com validação Pydantic
- AgentRegistry com autodiscovery
- Supervisor graph com agents-as-tools
- FastAPI endpoints (health, agents, chat)
- TDD em todos os componentes
- Infraestrutura de testes funcionando
