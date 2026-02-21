# ADR-002: Monorepo com Agent Registry

- **Status**: Accepted
- **Date**: 2026-02-21

---

## Context

O Life OS começa com 4 agentes especializados, mas a arquitetura deve suportar adição de novos agentes no futuro sem refatoração do código existente. Cada vez que um agente novo é criado, o supervisor precisa descobri-lo e disponibilizá-lo como tool — sem que nenhum arquivo Python existente precise ser editado.

Os requisitos para a estrutura do projeto eram:

- Adicionar um novo agente seja uma operação puramente declarativa (criar arquivos, não editar código)
- Código de infraestrutura compartilhada (model factory, memory, database) reutilizável entre agentes sem duplicação
- Cada agente seja desenvolvível e testável de forma isolada
- O supervisor descubra agentes disponíveis automaticamente em runtime
- A convenção de estrutura seja simples o suficiente para ser seguida sem documentação extra

A decisão de estrutura de repositório e de discovery de agentes determina quanto fricção existe para crescer o sistema.

---

## Decision

Usaremos um **monorepo** com todos os agentes em `src/agents/<slug>/`, combinado com um `AgentRegistry` central que descobre agentes automaticamente via `configs/agents/*.yaml`.

### Convenção de diretório por agente

Cada agente segue a mesma estrutura de arquivos:

```
src/agents/<slug>/
├── __init__.py
├── graph.py      # função build(config) → CompiledGraph
├── tools.py      # @tool functions específicas do agente
└── state.py      # TypedDict customizado (omitido se usar MessagesState padrão)
```

A função `build(config: dict) -> CompiledGraph` é o único contrato obrigatório entre o registry e o agente:

```python
# src/agents/life_purpose/graph.py
from langgraph.prebuilt import create_react_agent
from src.shared.models import get_model
from src.agents.life_purpose.tools import track_goal, list_goals, add_reflection

def build(config: dict) -> CompiledGraph:
    model = get_model(config["model"])
    system_prompt = Path(config["prompt_file"]).read_text()
    tools = [track_goal, list_goals, add_reflection]
    return create_react_agent(model, tools=tools, prompt=system_prompt)
```

### AgentRegistry com autodiscovery

O registry escaneia `configs/agents/*.yaml` na inicialização, importa dinamicamente o módulo de cada agente e registra o grafo compilado:

```python
# src/agents/registry.py
import importlib
from pathlib import Path
from langchain_core.tools import tool
import yaml

class AgentRegistry:
    def __init__(self) -> None:
        self._agents: dict[str, CompiledGraph] = {}

    def discover(self, configs_dir: str = "configs/agents") -> None:
        for config_file in sorted(Path(configs_dir).glob("*.yaml")):
            config = yaml.safe_load(config_file.read_text())
            slug = config["name"]
            module = importlib.import_module(f"src.agents.{slug}.graph")
            self._agents[slug] = module.build(config)

    def get(self, slug: str) -> CompiledGraph:
        if slug not in self._agents:
            raise KeyError(f"Agent '{slug}' not found in registry")
        return self._agents[slug]

    def all_as_tools(self) -> list:
        """Converte todos os agentes registrados em @tools para o supervisor."""
        tools = []
        for slug, graph in self._agents.items():
            config = self._load_config(slug)
            tools.append(self._agent_to_tool(slug, graph, config))
        return tools

    def _agent_to_tool(self, slug: str, graph: CompiledGraph, config: dict):
        description = config.get("description", f"Agente {slug}")

        @tool(name=f"{slug}_agent", description=description)
        def agent_tool(query: str, thread_id: str = "") -> str:
            result = graph.invoke(
                {"messages": [{"role": "user", "content": query}]},
                config={"configurable": {"thread_id": thread_id}}
            )
            return result["messages"][-1].content

        return agent_tool
```

### Como o supervisor usa o registry

```python
# src/supervisor/graph.py
from src.agents.registry import AgentRegistry

registry = AgentRegistry()
registry.discover()                  # escaneia configs/agents/*.yaml

supervisor = create_react_agent(
    model=get_model(supervisor_config["model"]),
    tools=registry.all_as_tools(),   # supervisor não conhece os agentes individualmente
    prompt=system_prompt,
)
```

### Adicionando um novo agente (checklist zero-código)

```
1. mkdir src/agents/nutrition/
2. touch src/agents/nutrition/__init__.py
3. Criar src/agents/nutrition/graph.py  → def build(config) → CompiledGraph
4. Criar src/agents/nutrition/tools.py  → @tool functions
5. Criar configs/agents/nutrition.yaml  → name, model, prompt_file, description
6. Criar prompts/nutrition.md           → system prompt em Markdown
```

Nenhum arquivo existente é modificado. Na próxima inicialização, o registry descobre `nutrition.yaml` e o supervisor passa a ter `nutrition_agent` como tool disponível.

---

## Alternatives Considered

### 1. Multi-repo (um repositório por agente)

Cada agente em seu próprio repositório Git, publicado como pacote Python interno (`life-os-agent-health`, `life-os-agent-finance`, etc.) e instalado como dependência do supervisor.

```
# Estrutura hipotética
github.com/user/life-os-supervisor        # depende dos pacotes abaixo
github.com/user/life-os-agent-health      # v1.2.0
github.com/user/life-os-agent-finance     # v0.9.1
github.com/user/life-os-agent-teaching    # v1.0.0
```

**Razão para rejeição**: A sobrecarga operacional supera os benefícios de isolamento para um sistema pessoal em desenvolvimento ativo:

- Mudança na interface compartilhada (ex: assinatura de `get_model()`) exige PRs em todos os repositórios
- Versionar dependências entre repos cria risco de incompatibilidade (supervisor v1.2 + health-agent v0.9)
- Não há benefício real de deploy independente — todos os agentes sobem juntos no mesmo container
- Refactoring transversal (ex: atualizar LangGraph de 0.3 para 0.4) vira um projeto de múltiplos repos

---

### 2. Monolito sem registry (agentes hardcoded no supervisor)

Importar e instanciar cada agente diretamente no código do supervisor, sem mecanismo de discovery:

```python
# src/supervisor/graph.py — abordagem hardcoded
from src.agents.life_purpose.graph import build as build_life_purpose
from src.agents.health_fitness.graph import build as build_health
from src.agents.finance.graph import build as build_finance
from src.agents.teaching.graph import build as build_teaching

life_purpose = build_life_purpose(load_config("life_purpose"))
health       = build_health(load_config("health_fitness"))
finance      = build_finance(load_config("finance"))
teaching     = build_teaching(load_config("teaching"))

supervisor = create_react_agent(model, tools=[
    wrap_as_tool(life_purpose),
    wrap_as_tool(health),
    wrap_as_tool(finance),
    wrap_as_tool(teaching),
])
```

**Razão para rejeição**: Viola o princípio Open/Closed — o arquivo `supervisor/graph.py` precisa ser modificado toda vez que um novo agente é adicionado ou removido. Com o registry, o supervisor é fechado para modificação e aberto para extensão por convenção de arquivo. O hardcode também impede testes que verificam que o registry descobre agentes corretamente.

---

### 3. Plugin system dinâmico via entry points do setuptools

Registrar agentes como entry points no `pyproject.toml`, usando o mecanismo de plugins do Python:

```toml
# pyproject.toml — abordagem de plugin
[project.entry-points."life_os.agents"]
life_purpose   = "src.agents.life_purpose.graph:build"
health_fitness = "src.agents.health_fitness.graph:build"
```

```python
# Descoberta via importlib.metadata
from importlib.metadata import entry_points

agents = {
    ep.name: ep.load()
    for ep in entry_points(group="life_os.agents")
}
```

**Razão para rejeição**: O mecanismo de entry points exige reinstalação do pacote (`pip install -e .`) toda vez que um novo agente é registrado — adicionando fricção desnecessária para um monorepo interno. O discovery por arquivo YAML é mais simples, não requer nenhuma etapa de build/install, e fica visível no sistema de arquivos sem precisar consultar metadados do Python. Entry points fazem sentido para plugins de terceiros instalados externamente; para agentes internos do mesmo repositório, é over-engineering.

---

## Consequences

### Positivas

- **Fricção zero para novos agentes**: criar arquivos seguindo a convenção é suficiente; nenhum arquivo existente é modificado — o supervisor descobre o novo agente na próxima inicialização
- **Refactoring atômico**: mudanças na infraestrutura compartilhada (`src/shared/`) afetam todos os agentes em um único commit, eliminando desincronização entre repositórios
- **Testes unificados**: `pytest tests/` na raiz cobre unit, component e integration tests de todos os agentes com uma única invocação
- **Convenção como documentação**: a estrutura `graph.py / tools.py / state.py` é autodocumentada — qualquer dev que abrir `src/agents/` entende imediatamente como criar um novo agente
- **Validação no startup**: o registry valida cada YAML e verifica que os módulos importam corretamente antes de servir tráfego, tornando erros de configuração imediatos e explícitos

### Negativas

- **Acoplamento de deploy**: todos os agentes são deployados juntos; não é possível atualizar um agente individualmente sem rebuild do container completo — aceitável para servidor pessoal com deploy manual, mas limitante se o sistema crescer para múltiplos usuários
- **Crescimento de startup time**: o registry compila todos os grafos na inicialização; com muitos agentes (>10), o cold start pode crescer visivelmente — mitigado com lazy compilation (compilar apenas na primeira invocação de cada agente)
- **Disciplina de convenção sem enforcement**: o autodiscovery depende que cada agente exponha `def build(config) -> CompiledGraph`; desvios causam erros em runtime, não em tempo de análise estática — mitigado com teste de contrato no registry que verifica a assinatura de cada `build()` descoberto
