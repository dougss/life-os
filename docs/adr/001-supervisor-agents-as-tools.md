# ADR-001: Supervisor com Agentes-como-Ferramentas

- **Status**: Accepted
- **Date**: 2026-02-21
- **Updated**: 2026-02-21 — Migrado para LangChain 1.0: `create_agent` (de `langchain.agents`) substitui `create_react_agent` (de `langgraph.prebuilt`, deprecated). Agents-as-tools é agora o padrão oficial do LangChain.

---

## Context

O Life OS precisa orquestrar 4 agentes especializados (Life Purpose, Health & Fitness, Finance, Teaching) sob um ponto central de controle. O usuário interage com um único endpoint de chat; o sistema decide internamente qual agente responde com base na intenção detectada.

Os requisitos para o padrão de orquestração eram:

- Decisão dinâmica de roteamento baseada em linguagem natural, sem regras hardcoded
- Contexto de conversa compartilhado e persistido entre turnos e entre invocações de agentes
- Controle total sobre o system prompt do supervisor (instrução de roteamento, tom, políticas)
- Testabilidade granular: supervisor isolável dos sub-agentes em testes unitários
- Extensibilidade: adicionar novo agente sem modificar o código do supervisor

O LangGraph oferece múltiplas abordagens para orquestração multi-agente. A escolha do padrão afeta diretamente a flexibilidade, a testabilidade e o custo de manutenção do sistema.

---

## Decision

Usaremos o padrão **supervisor com agentes-como-ferramentas**, implementado manualmente via `create_agent` do LangChain (`langchain.agents`). Cada agente especializado é compilado como um grafo independente e exposto ao supervisor como uma `@tool` do LangChain.

O supervisor é um agente ReAct que recebe a mensagem do usuário, decide qual tool (agente) invocar, e retorna a resposta final. Nenhum pacote de orquestração de alto nível é usado.

```python
# src/supervisor/graph.py
from langchain_core.tools import tool
from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from pathlib import Path
import yaml

# Cada agente especializado é wrappado como @tool
@tool
def life_purpose_agent(query: str) -> str:
    """Coach de propósito de vida. Use para metas de longo prazo,
    reflexões pessoais e planejamento de futuro."""
    result = compiled_life_purpose_graph.invoke(
        {"messages": [{"role": "user", "content": query}]},
        config={"configurable": {"thread_id": current_thread_id}}
    )
    return result["messages"][-1].content

@tool
def health_fitness_agent(query: str) -> str:
    """Especialista em saúde e fitness. Use para treinos, dieta,
    peso e composição corporal."""
    result = compiled_health_graph.invoke(
        {"messages": [{"role": "user", "content": query}]},
        config={"configurable": {"thread_id": current_thread_id}}
    )
    return result["messages"][-1].content

@tool
def finance_agent(query: str) -> str:
    """Advisor financeiro. Use para gastos, investimentos,
    orçamento e liberdade financeira."""
    ...

@tool
def teaching_agent(query: str) -> str:
    """Professor de inglês e outras disciplinas. Use para vocabulário,
    gramática e sessões de estudo."""
    ...

# Supervisor é um create_agent com as tools dos sub-agentes
config = yaml.safe_load(Path("configs/supervisor.yaml").read_text())
system_prompt = Path("prompts/supervisor.md").read_text()
model = init_chat_model(config["model"]["name"], model_provider=config["model"]["provider"])

supervisor = create_agent(
    model=model,
    tools=[life_purpose_agent, health_fitness_agent, finance_agent, teaching_agent],
    system_prompt=system_prompt,
)
```

O system prompt em `prompts/supervisor.md` instrui o supervisor sobre quando invocar cada agente. A configuração de modelo fica em `configs/supervisor.yaml`. Nenhum desses parâmetros é hardcoded em Python — seguindo o padrão YAML+Markdown do projeto (ADR-007).

---

## Alternatives Considered

### 1. Pacote `langgraph-supervisor`

O pacote oficial `langgraph-supervisor` oferece uma API declarativa de alto nível:

```python
from langgraph_supervisor import create_supervisor

supervisor = create_supervisor(
    agents=[life_purpose_graph, health_graph, finance_graph, teaching_graph],
    model=model,
).compile()
```

**Razão para rejeição**: O pacote abstrai o grafo interno, impedindo:

- Controle granular sobre o system prompt de roteamento (essencial para ajustar comportamento sem código)
- Passagem de `RunnableConfig` customizado por invocação de sub-agente
- Injeção de `thread_id` e metadados de contexto nos sub-agentes
- Visibilidade sobre como o LangGraph compila o grafo internamente

A documentação oficial do LangGraph recomenda o padrão manual para casos de produção que exijam customização. Para um sistema pessoal onde o comportamento de roteamento precisa ser iterado frequentemente via prompt, o controle granular supera a conveniência da API de alto nível.

---

### 2. Swarm Pattern (handoffs ponto-a-ponto)

No padrão swarm, agentes se transferem o controle diretamente uns aos outros via `Command(goto=...)`, sem supervisor central:

```python
from langgraph.types import Command

@tool
def transfer_to_health_agent() -> Command:
    """Transferir para o agente de saúde."""
    return Command(goto="health_fitness_agent")

# Cada agente pode chamar transfer_to_* para delegar
life_purpose = create_agent(model, tools=[transfer_to_health, transfer_to_finance, ...])
health = create_agent(model, tools=[transfer_to_life_purpose, transfer_to_finance, ...])
```

**Razão para rejeição**: O swarm pattern distribui a lógica de roteamento entre todos os agentes. Isso cria:

- **Acoplamento N×N**: cada agente precisa conhecer todos os outros para transferir controle
- **Ausência de ponto central**: impossível aplicar políticas transversais (logging, rate limiting, safety) de forma uniforme
- **Contexto fragmentado**: sem supervisor, manter o histórico global da conversa exige sincronização explícita entre agentes
- **Debug complexo**: rastrear por qual agente a conversa passou requer instrumentação em múltiplos pontos

Para um sistema pessoal com memória de longo prazo e necessidade de auditoria de decisões, o supervisor centralizado é preferível.

---

### 3. Sequential Chain (pipeline fixo)

Uma cadeia sequencial executa agentes em ordem pré-determinada, passando o output de um como input do próximo:

```python
from langchain_core.runnables import RunnableSequence

# Classifier → Router → Agent — fluxo fixo
pipeline = intent_classifier | router | agent_dispatcher
result = pipeline.invoke({"message": user_input})
```

**Razão para rejeição**: O pipeline fixo não é adequado para um assistente conversacional onde qualquer agente pode ser o correto dependendo da mensagem:

- **Dois round-trips de LLM no mínimo**: classificador de intenção + agente especializado, aumentando latência
- **Sem flexibilidade de multi-turn**: o pipeline não mantém estado entre turnos de conversa
- **Rigidez de fluxo**: adicionar um novo agente exige modificar o pipeline — viola o requisito de extensibilidade zero-código
- **Sem ReAct**: o supervisor não pode raciocinar sobre quando chamar múltiplos agentes em sequência para uma mesma query

O padrão ReAct do `create_agent` unifica classificação de intenção e execução do agente em um único LLM call, reduzindo latência e mantendo flexibilidade.

---

## Consequences

### Positivas

- **Controle total de prompt**: o system prompt em `prompts/supervisor.md` é o único ponto de controle do roteamento — editável sem tocar em código Python
- **Testabilidade independente**: supervisor e sub-agentes são compiláveis e testáveis de forma isolada com `MemorySaver`; um mock de tool substitui qualquer sub-agente em testes unitários
- **Extensibilidade zero-código**: adicionar um novo agente = criar `@tool` wrapper + YAML + prompt; o grafo do supervisor não muda (ver ADR-002 sobre AgentRegistry)
- **Observabilidade nativa**: cada tool call do supervisor aparece nos checkpoints do PostgreSQL e no LangSmith como evento discreto, permitindo auditoria do fluxo de decisões
- **Modelos heterogêneos**: supervisor e cada sub-agente podem usar modelos diferentes via `init_chat_model` — ex: supervisor com Claude Opus, Teaching com Llama3 local

### Negativas

- **Boilerplate de wrapper por agente**: cada sub-agente precisa de uma função `@tool` com docstring precisa (o LLM usa a docstring para decidir quando invocar); mitigado pelo `AgentRegistry` com autodiscovery que gera as tools automaticamente
- **Pressão de context window**: o histórico de tool calls acumula no contexto do supervisor a cada turno; conversas longas podem aproximar o limite do modelo — mitigado com sumarização periódica em `src/shared/memory.py`
- **Latência de inicialização**: compilar 4+ grafos no startup do servidor tem custo inicial de ~2-3s; aceitável para um servidor pessoal que fica ligado continuamente e não tem cold start frequente
