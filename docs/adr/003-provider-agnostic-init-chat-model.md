# ADR-003: Provider-Agnostic via `init_chat_model`

- **Status**: Accepted
- **Date**: 2026-02-21
- **Updated**: 2026-02-21 — Model identifiers atualizados para incluir data de release (formato: `claude-<family>-<date>`). `init_chat_model` permanece em `langchain.chat_models` sem mudança de path.

---

## Context

O Life OS suporta múltiplos providers de LLM: Anthropic (Claude) para agentes que exigem alta capacidade de raciocínio, OpenAI (GPT) como alternativa, e Ollama para modelos locais em casos de uso sensíveis a privacidade ou custo. Cada agente pode usar um provider diferente — por exemplo, o supervisor usando Claude Opus e o agente Teaching usando Llama3 local.

Os requisitos para o gerenciamento de modelos eram:

- Trocar o provider ou modelo de um agente deve ser uma mudança de configuração, não de código
- O código dos agentes não deve saber qual provider está sendo usado — apenas receber um `BaseChatModel`
- Adicionar suporte a um novo provider não deve exigir modificação nos agentes existentes
- Testes devem conseguir substituir qualquer modelo por um fake sem alterar o código do agente

A questão central: onde instanciar os modelos e como isolar o código de negócio da escolha de provider?

---

## Decision

Usaremos `init_chat_model()` do LangChain como única factory de modelos em todo o projeto. Nenhum módulo importará `ChatAnthropic`, `ChatOpenAI`, `ChatOllama` ou qualquer classe concreta de provider diretamente.

### Factory centralizada em `src/shared/models.py`

```python
# src/shared/models.py
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

def get_model(model_config: dict) -> BaseChatModel:
    """Instancia um modelo LLM a partir de configuração YAML.

    Args:
        model_config: dicionário com 'name', 'provider' e parâmetros opcionais.

    Returns:
        BaseChatModel compatível com LangChain e LangGraph.
    """
    return init_chat_model(
        model=model_config["name"],
        model_provider=model_config["provider"],
        temperature=model_config.get("temperature", 0.3),
        max_tokens=model_config.get("max_tokens"),
        base_url=model_config.get("base_url"),   # necessário para Ollama
    )
```

### Configuração por agente via YAML

Cada agente declara seu próprio modelo no YAML. Providers diferentes convivem sem nenhuma mudança de código:

```yaml
# configs/supervisor.yaml — modelo de alta capacidade para roteamento
name: "supervisor"
model:
  name: "claude-opus-4-5-20251101"
  provider: "anthropic"
  temperature: 0.1 # baixo: decisões de roteamento devem ser consistentes
```

```yaml
# configs/agents/life_purpose.yaml — Claude Sonnet para coaching
name: "life_purpose"
model:
  name: "claude-sonnet-4-5-20250929"
  provider: "anthropic"
  temperature: 0.4 # médio: respostas reflexivas mas não determinísticas
```

```yaml
# configs/agents/health_fitness.yaml — Claude Sonnet para dados estruturados
name: "health_fitness"
model:
  name: "claude-sonnet-4-5-20250929"
  provider: "anthropic"
  temperature: 0.2 # baixo: precisão no registro de métricas
```

```yaml
# configs/agents/finance.yaml — Claude Sonnet para análise financeira
name: "finance"
model:
  name: "claude-sonnet-4-5-20250929"
  provider: "anthropic"
  temperature: 0.1 # baixo: cálculos e dados financeiros exigem consistência
```

```yaml
# configs/agents/teaching.yaml — Llama3 local para prática de inglês
name: "teaching"
model:
  name: "llama3.2"
  provider: "ollama"
  temperature: 0.5 # mais criativo para geração de exemplos e exercícios
  base_url: "http://host.docker.internal:11434"
```

### Uso nos agentes — sem acoplamento ao provider

O código de cada agente é idêntico independente do provider configurado:

```python
# src/agents/life_purpose/graph.py
from src.shared.models import get_model   # única importação necessária

def build(config: dict) -> CompiledGraph:
    model = get_model(config["model"])    # retorna BaseChatModel — não sabe o provider
    system_prompt = Path(config["prompt_file"]).read_text()
    tools = [track_goal, list_goals, add_reflection]
    return create_agent(model, tools=tools, prompt=system_prompt)
```

```python
# src/agents/teaching/graph.py — código IDÊNTICO ao acima
from src.shared.models import get_model

def build(config: dict) -> CompiledGraph:
    model = get_model(config["model"])    # retorna Llama3 via Ollama — código não mudou
    system_prompt = Path(config["prompt_file"]).read_text()
    tools = [add_vocabulary, get_due_reviews, log_review_response]
    return create_agent(model, tools=tools, prompt=system_prompt)
```

### Uso em testes — substituição trivial

Em testes unitários, o modelo é substituído sem alterar o código do agente:

```python
# tests/unit/agents/test_life_purpose_tools.py
from langchain_core.language_models.fake import FakeListChatModel

def test_agent_builds_correctly():
    config = {
        "model": {"name": "fake", "provider": "fake"},
        "prompt_file": "prompts/life_purpose.md"
    }
    # FakeListChatModel é injetado via config — sem patch, sem mock
    agent = build(config)
    assert agent is not None
```

Para testes de componente que precisam de um LLM real mas barato:

```yaml
# configs/agents/life_purpose.test.yaml
model:
  name: "claude-haiku-4-5"
  provider: "anthropic"
  temperature: 0.0 # temperature=0 para máxima reprodutibilidade
```

---

## Alternatives Considered

### 1. Importação direta das classes de provider

Instanciar o modelo concreto diretamente no código de cada agente:

```python
# abordagem rejeitada — acoplamento direto ao provider
from langchain_anthropic import ChatAnthropic

def build(config: dict) -> CompiledGraph:
    model = ChatAnthropic(
        model="claude-sonnet-4-5-20250929",
        temperature=0.3
    )
    ...
```

**Razão para rejeição**: Acopla o código ao provider em três pontos simultâneos: o import, o nome da classe e os parâmetros do construtor. Trocar de Anthropic para OpenAI exige editar código Python (import + classe + parâmetros) em vez de uma linha de YAML. Em testes, seria necessário mockar classes concretas de provider ao invés de apenas substituir a config. Com 4 agentes e um supervisor, isso seria 5 arquivos modificados para cada troca de provider.

---

### 2. Abstração própria com `if/elif` por provider

Criar uma factory interna que mapeia strings de provider para classes concretas:

```python
# abordagem rejeitada — factory caseira
from langchain_anthropic import ChatAnthropic
from langchain_openai import ChatOpenAI
from langchain_ollama import ChatOllama

def get_model(provider: str, model: str, **kwargs) -> BaseChatModel:
    if provider == "anthropic":
        return ChatAnthropic(model=model, **kwargs)
    elif provider == "openai":
        return ChatOpenAI(model=model, **kwargs)
    elif provider == "ollama":
        return ChatOllama(model=model, **kwargs)
    else:
        raise ValueError(f"Provider não suportado: {provider}")
```

**Razão para rejeição**: Reinventa exatamente o que `init_chat_model` já oferece, com menos robustez e mais manutenção. Adicionar um novo provider (ex: Google Gemini, Mistral, Cohere) exige editar esta factory — o mesmo problema que a alternativa 1, apenas deslocado para um único arquivo. O `init_chat_model` do LangChain suporta dezenas de providers via lazy import sem nenhuma mudança de código. A factory própria também replica bugs e edge cases que o LangChain já tratou (configuração de timeout, retry, streaming).

---

### 3. LiteLLM como proxy de provider

Usar LiteLLM como camada de abstração universal, expondo uma API OpenAI-compatible para todos os providers:

```python
# abordagem rejeitada — LiteLLM proxy
from langchain_openai import ChatOpenAI

# LiteLLM normaliza qualquer provider para a interface OpenAI
model = ChatOpenAI(
    model="anthropic/claude-sonnet-4-5-20250929",   # prefixo de provider no nome do modelo
    base_url="http://localhost:4000",       # servidor LiteLLM local
    api_key="sk-litellm-key"
)
```

**Razão para rejeição**: Introduz um serviço adicional (o proxy LiteLLM) que precisa ser gerenciado, monitorado e mantido em funcionamento para que qualquer LLM funcione. Em caso de falha do proxy, todos os agentes ficam inativos. A complexidade operacional de um proxy local não se justifica quando o `init_chat_model` já resolve o problema de abstração de provider sem infraestrutura adicional. LiteLLM faz sentido para equipes que precisam centralizar billing e rate limiting em múltiplos usuários — não para um sistema pessoal.

---

## Consequences

### Positivas

- **Troca de provider zero-código**: mudar de `anthropic:claude-sonnet-4-5-20250929` para `openai:gpt-4o` em um agente é editar duas linhas no YAML e reiniciar o servidor — nenhum Python é tocado
- **Providers heterogêneos por agente**: o supervisor usa Claude Opus para roteamento preciso enquanto o agente Teaching usa Llama3 local para privacidade e custo zero — ambos com o mesmo código de `build()`
- **Testes desacoplados do provider**: substituir por `FakeListChatModel` ou por um modelo de baixo custo em testes não exige patch ou mock de classes concretas
- **Suporte automático a novos providers**: quando o LangChain adiciona suporte a um novo provider (ex: Gemini, Mistral), o Life OS herda o suporte sem nenhuma mudança de código
- **Parâmetros normalizados**: `init_chat_model` normaliza parâmetros comuns (`temperature`, `max_tokens`) entre providers, eliminando diferenças de API que seriam tratadas manualmente na factory própria

### Negativas

- **Erros de configuração em runtime**: um `provider` inválido no YAML só é detectado quando `get_model()` é chamado na inicialização, não em tempo de análise estática — mitigado com validação do schema YAML pelo `AgentRegistry` antes de importar os módulos dos agentes
- **Dependência do pacote `langchain`**: `init_chat_model` faz parte de `langchain` (não `langchain-core`), adicionando essa dependência obrigatória ao projeto; irrelevante na prática, pois o projeto já depende de LangChain para outras funcionalidades
- **Descoberta de parâmetros menos explícita**: IDEs não conseguem inferir quais parâmetros cada provider aceita via `init_chat_model`; configurações inválidas (ex: `max_tokens` não suportado pelo provider) falham em runtime — mitigado com testes de smoke que invocam `get_model()` para cada agente na inicialização do registry
