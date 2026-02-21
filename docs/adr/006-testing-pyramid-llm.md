# ADR-006: Pirâmide de Testes Adaptada para Sistemas LLM

- **Status**: Accepted
- **Date**: 2026-02-21

---

## Context

O Life OS é um sistema onde grande parte do comportamento é mediado por LLMs — componentes fundamentalmente não-determinísticos. Estratégias de teste convencionais baseadas em comparação exata de output não funcionam: o mesmo prompt pode gerar respostas ligeiramente diferentes a cada invocação, mesmo com `temperature=0`.

TDD é obrigatório no projeto, mas o ciclo RED → GREEN → REFACTOR precisa ser viável. Um sistema onde cada teste exige uma chamada real de LLM tem ciclo de feedback de 5–15 segundos por teste e custo de API acumulado que desincentiva rodar a suite frequentemente. O oposto — não testar o comportamento real do LLM — dá falsa confiança: testes podem passar enquanto o sistema não roteia corretamente.

Os requisitos para a estratégia de teste eram:

- Ciclo TDD viável: testes unitários completam em <5s sem chamadas de API
- Cobertura real: testes de integração validam que o supervisor roteia corretamente e que agentes invocam tools esperadas
- Custo controlado: chamadas de LLM real ficam restritas a testes gated — não rodam em pre-commit
- Asserções robustas: testes não quebram por variação de wording no output do LLM

---

## Decision

Adotaremos uma **pirâmide de testes em três níveis** adaptada para sistemas LLM. Cada nível isola o LLM de forma crescente do mais rápido/barato (unitário) ao mais lento/real (integração).

```
              ┌─────┐
              │ INT │  LLM real + PostgreSQL — gated, roda diariamente
             ┌┴─────┴┐
             │  COMP  │  MemorySaver + dados fake — todo PR
            ┌┴────────┴┐
            │   UNIT    │  Mock LLM, funções puras — todo commit
            └───────────┘
```

### Nível 1 — Testes Unitários (todo commit, <5s)

Testam tools, factories, validators e reducers em isolamento total. O LLM não é invocado — tools são chamadas diretamente como funções Python.

**O que assertar**: que a tool executa a lógica correta, persiste no banco, retorna o formato esperado.

```python
# tests/unit/agents/test_life_purpose_tools.py
import pytest
from unittest.mock import AsyncMock, patch
from src.agents.life_purpose.tools import track_goal, list_goals

async def test_track_goal_persists_and_returns_id(db_session):
    result = await track_goal.ainvoke({
        "title": "Aprender inglês fluente",
        "area_name": "Crescimento Pessoal",
        "deadline": "2026-12-31"
    })

    # Assertar estrutura e side effects — nunca o texto exato
    assert result["id"] is not None
    assert result["status"] == "active"
    assert result["title"] == "Aprender inglês fluente"

    # Verificar side effect no banco
    row = await db_session.fetchrow("SELECT * FROM goals WHERE id = $1", result["id"])
    assert row is not None
    assert row["area_id"] is not None   # área foi resolvida por nome

async def test_list_goals_returns_only_active(db_session, seed_goals):
    # seed_goals cria: 2 active, 1 completed, 1 paused
    result = await list_goals.ainvoke({"status": "active"})

    assert len(result) == 2
    assert all(g["status"] == "active" for g in result)

def test_agent_factory_loads_config_without_llm():
    from src.agents.base import create_agent_from_config
    # build() é chamado mas o LLM não é invocado — apenas validação de estrutura
    agent = create_agent_from_config("configs/agents/life_purpose.yaml")
    assert agent is not None
```

```python
# tests/unit/shared/test_model_factory.py
from src.shared.models import get_model
from langchain_core.language_models.fake import FakeListChatModel

def test_get_model_returns_base_chat_model():
    config = {"name": "claude-haiku-4-5", "provider": "anthropic", "temperature": 0.3}
    # Em CI sem API key, substituir pelo fake via env ou config de teste
    model = get_model(config)
    assert hasattr(model, "invoke")

def test_agent_builds_with_fake_model():
    from src.agents.life_purpose.graph import build
    fake_model = FakeListChatModel(responses=["Meta criada com sucesso."])
    # Injetar fake via config — sem patch, sem monkey-patching
    config = yaml.safe_load(Path("configs/agents/life_purpose.yaml").read_text())
    config["_model_override"] = fake_model   # convenção de teste
    agent = build(config)
    assert agent is not None
```

### Nível 2 — Testes de Componente (todo PR, <30s)

Testam o fluxo completo de um grafo individual com `MemorySaver` (in-memory, sem PostgreSQL real). O LLM pode ser real com modelo barato (`claude-haiku-4-5`, `temperature=0`) ou substituído por fake para testes puramente estruturais.

**O que assertar**: que o grafo responde, que a tool correta foi chamada, que o estado é atualizado. Nunca o texto exato da resposta.

```python
# tests/component/test_life_purpose_graph.py
import pytest
from langgraph.checkpoint.memory import MemorySaver
from src.agents.life_purpose.graph import build
import yaml
from pathlib import Path

@pytest.fixture
def life_purpose_app():
    config = yaml.safe_load(Path("configs/agents/life_purpose.yaml").read_text())
    config["model"]["name"] = "claude-haiku-4-5"   # modelo barato para testes
    config["model"]["temperature"] = 0              # máxima reprodutibilidade
    agent = build(config)
    return agent.compile(checkpointer=MemorySaver())

async def test_agent_responds_to_goal_query(life_purpose_app):
    result = await life_purpose_app.ainvoke(
        {"messages": [{"role": "user", "content": "Quais são minhas metas ativas?"}]},
        config={"configurable": {"thread_id": "test-comp-1"}}
    )

    # Assertar estrutura — nunca comparar strings de resposta LLM
    assert len(result["messages"]) > 1
    last = result["messages"][-1]
    assert last.role == "assistant"
    assert len(last.content) > 0

async def test_agent_calls_list_goals_tool(life_purpose_app):
    result = await life_purpose_app.ainvoke(
        {"messages": [{"role": "user", "content": "Liste minhas metas de crescimento pessoal"}]},
        config={"configurable": {"thread_id": "test-comp-2"}}
    )

    # Verificar que a tool correta foi chamada — assertar comportamento, não texto
    tool_calls = [
        tc
        for msg in result["messages"]
        if hasattr(msg, "tool_calls") and msg.tool_calls
        for tc in msg.tool_calls
    ]
    tool_names = [tc["name"] for tc in tool_calls]
    assert "list_goals" in tool_names   # tool foi invocada

async def test_agent_maintains_context_across_turns(life_purpose_app):
    thread = {"configurable": {"thread_id": "test-comp-context"}}

    await life_purpose_app.ainvoke(
        {"messages": [{"role": "user", "content": "Minha meta é correr 5km"}]}, config=thread
    )
    result = await life_purpose_app.ainvoke(
        {"messages": [{"role": "user", "content": "O que eu disse que quero fazer?"}]}, config=thread
    )

    # Verificar que contexto foi mantido — assertar presença de palavra-chave, não frase exata
    last_content = result["messages"][-1].content.lower()
    assert any(kw in last_content for kw in ["5km", "correr", "corrida", "meta"])
```

### Nível 3 — Testes de Integração (gated, roda diariamente)

Testam o supervisor roteando entre agentes reais com LLM real, PostgreSQL real e sem mocks. Marcados com `@pytest.mark.integration` — não rodam em pre-commit nem em CI de PR, apenas em pipeline noturno ou manualmente.

**O que assertar**: que o supervisor chamou o agente correto, que o estado persistiu no PostgreSQL, que o dual-write funcionou.

```python
# tests/integration/test_supervisor_routing.py
import pytest
from src.supervisor.graph import build_supervisor

pytestmark = pytest.mark.integration

@pytest.fixture
async def supervisor(postgres_checkpointer):
    sup = build_supervisor()
    return sup.compile(checkpointer=postgres_checkpointer)

async def test_supervisor_routes_fitness_query_to_health_agent(supervisor):
    result = await supervisor.ainvoke(
        {"messages": [{"role": "user", "content": "Preciso de um treino de peito para hoje"}]},
        config={"configurable": {"thread_id": "test-int-routing-1"}}
    )

    # Assertar qual agente foi chamado — não o conteúdo da resposta
    tool_calls = [
        tc["name"]
        for msg in result["messages"]
        if hasattr(msg, "tool_calls") and msg.tool_calls
        for tc in msg.tool_calls
    ]
    assert "health_fitness_agent" in tool_calls
    assert "finance_agent" not in tool_calls    # garantir que NÃO roteou errado

async def test_dual_write_persists_messages(supervisor, db_pool, test_user):
    thread_id = "test-int-dualwrite-1"
    conversation = await create_test_conversation(db_pool, test_user["id"], thread_id)

    await supervisor.ainvoke(
        {"messages": [{"role": "user", "content": "Qual é minha meta financeira?"}]},
        config={"configurable": {"thread_id": thread_id}}
    )

    # Verificar dual-write: mensagem deve estar na tabela legível, não apenas no checkpoint
    messages = await db_pool.fetch(
        "SELECT role, content FROM messages WHERE conversation_id = $1 ORDER BY created_at",
        conversation["id"]
    )
    assert len(messages) >= 2           # user + assistant no mínimo
    assert messages[0]["role"] == "user"
    assert messages[1]["role"] == "assistant"
    assert len(messages[1]["content"]) > 0
```

### Regras de asserção para LLM (não-determinístico)

```python
# ✅ CORRETO — assertar comportamento e estrutura
assert "list_goals" in tool_names                    # tool foi chamada
assert result["status"] == "active"                  # campo estruturado
assert len(messages) >= 2                            # cardinalidade
assert any(kw in response for kw in ["5km", "meta"]) # palavra-chave semântica
assert row is not None                               # side effect no banco

# ❌ ERRADO — assertar texto exato de LLM
assert response == "Sua meta foi criada com sucesso!"  # frágil: varia a cada run
assert "Meta criada" in response                       # frágil: LLM pode reformular
assert response.startswith("Aqui estão suas metas:")  # frágil: formato pode mudar
```

### Configuração do pytest

```toml
# pyproject.toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
markers = [
    "integration: chama LLM real e PostgreSQL — apenas em pipeline noturno",
]
testpaths = ["tests"]

[tool.pytest.ini_options.filterwarnings]
ignore = "DeprecationWarning"
```

```bash
# Rodando os níveis separadamente
pytest tests/unit/ -v                              # <5s — todo commit
pytest tests/component/ -v                        # <2min — todo PR
pytest tests/integration/ -v -m integration       # gated — pipeline noturno
```

---

## Alternatives Considered

### 1. Sem testes automatizados

Testar o sistema manualmente conversando com os agentes a cada mudança.

**Razão para rejeição**: Inviável para garantir que mudanças em um agente não quebram outro. Regressões em routing do supervisor seriam detectadas apenas em produção (uso real). O ciclo de debug de "mudei o prompt do supervisor, agora o agente errado responde" sem testes automatizados pode levar horas. TDD é requisito não-negociável do projeto.

---

### 2. Testes apenas manuais com checklist

Manter um checklist de cenários a testar manualmente antes de cada deploy:

```markdown
## Checklist de deploy

- [ ] Testar query sobre treino → responde Health agent
- [ ] Testar query sobre meta → responde Life Purpose agent
- [ ] Testar contexto multi-turn → lembra informações anteriores
```

**Razão para rejeição**: Checklists manuais não escalam com a complexidade do sistema. Com 4 agentes e um supervisor, o número de combinações de routing cresce fatorialmente. Humans pulam itens sob pressão de tempo. Não detectam regressões em código de infraestrutura (ex: bug no dual-write que só aparece em sequências específicas de mensagens). A automação dos testes de integração cobre esses cenários de forma reprodutível.

---

### 3. Snapshot testing de respostas LLM

Capturar respostas do LLM na primeira execução e comparar nas execuções seguintes, aceitando variações menores:

```python
# abordagem rejeitada
def test_life_purpose_response(snapshot):
    result = agent.invoke({"messages": [{"role": "user", "content": "Minhas metas?"}]})
    assert result["messages"][-1].content == snapshot  # syrupy / pytest-snapshot
```

**Razão para rejeição**: Snapshots de LLM são frágeis por natureza — qualquer atualização de modelo, mudança de temperatura ou ajuste no system prompt invalida todos os snapshots existentes. O custo de manutenção de snapshots LLM supera o benefício: o desenvolvedor vira curador de textos gerados em vez de focar em comportamento. Pior, snapshots passam quando a resposta está errada mas parecida com a anterior. A abordagem de assertar tool calls e side effects é mais robusta e agnóstica ao modelo usado.

---

### 4. LLM-as-judge para todas as asserções

Usar um segundo LLM para avaliar se a resposta do primeiro LLM está correta:

```python
# abordagem rejeitada
async def test_response_quality(life_purpose_app):
    result = await life_purpose_app.ainvoke(...)
    response = result["messages"][-1].content

    # Segundo LLM julga se a resposta é adequada
    judge = ChatAnthropic(model="claude-opus-4-5")
    verdict = await judge.ainvoke([
        {"role": "user", "content": f"A resposta '{response}' está correta para um coach de metas? Responda apenas SIM ou NÃO."}
    ])
    assert "SIM" in verdict.content
```

**Razão para rejeição**: Duplica o custo de API por teste (dois LLMs por asserção), adiciona não-determinismo em cascata (o judge também varia), e cria dependência circular (testamos LLM com LLM). LLM-as-judge é válido para avaliações de qualidade periódicas fora do ciclo de TDD — não como mecanismo de asserção em testes unitários ou de componente que rodam em cada commit. Para verificar que `list_goals` foi chamada, um `assert "list_goals" in tool_names` é determinístico, instantâneo e gratuito.

---

## Consequences

### Positivas

- **Ciclo TDD viável**: testes unitários completam em <5s sem chamadas de API — iteração rápida é possível mesmo com TDD rigoroso aplicado a tools individuais
- **Custo de API controlado**: apenas testes de integração (gated) consomem créditos de LLM; unit e component rodam de graça ou com Haiku (modelo mais barato)
- **Asserções robustas**: verificar tool calls e side effects no banco é 100% determinístico — testes não quebram com variações de wording do LLM
- **Isolamento de falhas**: quando um teste de integração falha, os testes unitários já confirmam que as tools individuais funcionam — o problema está no prompt de roteamento ou no sistema, não na lógica de negócio
- **Cobertura de dual-write**: testes de integração validam explicitamente que mensagens aparecem na tabela legível após a invocação, detectando bugs silenciosos de consistência

### Negativas

- **Cobertura de qualidade de resposta limitada**: testes automatizados não detectam regressões de qualidade nas respostas geradas — se o LLM passar a responder de forma menos útil, os testes continuam verdes; mitigado com sessões manuais de avaliação periódica (quinzenal) e testes de smoke com LLM-as-judge fora do ciclo de CI
- **Disciplina de marcação obrigatória**: testes de integração precisam de `@pytest.mark.integration`; um teste esquecido sem a marcação pode tornar o CI de PR lento e custoso — mitigado com hook de pre-push que verifica que nenhum arquivo em `tests/integration/` importa sem a marcação
- **MemorySaver vs PostgresSaver**: testes de componente com `MemorySaver` não detectam bugs específicos da implementação do `AsyncPostgresSaver` — mitigado com pelo menos um teste de integração por agente que valida persistência real no PostgreSQL
