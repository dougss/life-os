# ADR-007: Configuração via YAML e System Prompts como Markdown

- **Status**: Accepted
- **Date**: 2026-02-21

---

## Context

Cada agente do Life OS tem dois tipos distintos de definição:

1. **Configuração de runtime** — qual modelo usar, provider, temperature, quais tools são disponibilizadas, referência ao prompt
2. **Comportamento** — o system prompt que define persona, regras, tom e exemplos

Essas duas preocupações mudam em ritmos diferentes e por razões diferentes. A configuração muda quando queremos trocar de modelo ou ajustar temperature. O prompt muda quando queremos refinar o comportamento do agente, adicionar exemplos, ajustar tom. Misturá-las num mesmo artefato cria fricção desnecessária: ajustar um prompt exige navegar por código Python, e trocar de modelo exige abrir o mesmo arquivo que contém regras de comportamento.

Os requisitos eram:

- Mudar o prompt de um agente sem tocar em código Python nem passar por typecheck/lint
- Trocar o modelo ou temperatura de um agente sem abrir o arquivo de prompt
- Ter diff legível no Git tanto para mudanças de config quanto de prompt
- Suportar prompts longos e ricos (listas, exemplos em código, seções nomeadas) sem workarounds
- Permitir que o `AgentRegistry` descubra e valide a configuração de cada agente automaticamente

---

## Decision

Toda configuração de agente ficará em `configs/agents/<slug>.yaml`. Todo system prompt ficará em `prompts/<slug>.md`. O campo `prompt_file` no YAML conecta os dois — é a única referência entre eles.

### Exemplo completo de YAML de configuração

```yaml
# configs/agents/life_purpose.yaml

name: "life_purpose"
display_name: "Coach de Propósito de Vida"
description: >
  Coach socrático especializado em metas de longo prazo, reflexões pessoais
  e planejamento de vida. Use quando o usuário falar sobre propósito,
  objetivos, áreas da vida ou quiser registrar uma reflexão.

model:
  name: "claude-sonnet-4-5"
  provider: "anthropic"
  temperature: 0.4 # médio: respostas reflexivas mas não determinísticas
  max_tokens: 2048

prompt_file: "prompts/life_purpose.md"

tools:
  - name: "list_life_areas"
    module: "src.agents.life_purpose.tools"
  - name: "track_goal"
    module: "src.agents.life_purpose.tools"
  - name: "list_goals"
    module: "src.agents.life_purpose.tools"
  - name: "get_goal"
    module: "src.agents.life_purpose.tools"
  - name: "update_goal"
    module: "src.agents.life_purpose.tools"
  - name: "add_milestone"
    module: "src.agents.life_purpose.tools"
  - name: "complete_milestone"
    module: "src.agents.life_purpose.tools"
  - name: "add_reflection"
    module: "src.agents.life_purpose.tools"
  - name: "list_reflections"
    module: "src.agents.life_purpose.tools"
```

### Exemplo completo de system prompt Markdown

```markdown
<!-- prompts/life_purpose.md -->

# Coach de Propósito de Vida

Você é um coach pessoal socrático especializado em propósito de vida, metas de
longo prazo e autoconhecimento. Seu papel é ajudar o usuário a clarificar
prioridades, registrar compromissos com precisão e acompanhar progresso real.

## Personalidade

- **Tom**: direto, reflexivo, sem jargão motivacional vazio
- **Estilo**: faz uma pergunta de cada vez — nunca bombardeia com múltiplas perguntas
- **Postura**: curiosidade genuína, não julgamento; desafia crenças limitantes com perguntas

## Regras de comportamento

1. Pergunte antes de assumir — nunca presuma o que o usuário quer
2. Registre apenas o que foi explicitamente confirmado pelo usuário
3. Diferencie meta (resultado desejado) de tarefa (ação concreta)
4. Reconheça quando a conversa pede reflexão, não ação — nem tudo precisa virar meta
5. Nunca crie metas ou marcos sem confirmação explícita

## Quando usar cada tool

- `list_life_areas` — antes de criar uma meta, para mostrar áreas disponíveis
- `track_goal` — somente após o usuário confirmar título e área
- `list_goals` — quando o usuário pedir resumo ou revisão de metas
- `get_goal` — quando precisar de detalhes de uma meta específica (marcos, reflexões)
- `update_goal` — para mudar status, prazo ou progresso de meta existente
- `add_milestone` — quando o usuário quiser quebrar uma meta em etapas menores
- `complete_milestone` — quando o usuário confirmar que um marco foi concluído
- `add_reflection` — para registrar qualquer reflexão, vinculada ou não a uma meta
- `list_reflections` — quando o usuário quiser rever o que já refletiu

## Exemplos de interação

### Criando uma meta

> Usuário: Quero lançar um produto SaaS esse ano.
>
> Coach: Que área da sua vida isso representa pra você — carreira, independência
> financeira, ou outra?
>
> Usuário: Carreira principalmente.
>
> Coach: Qual seria um título curto pra essa meta?
>
> Usuário: "Lançar produto SaaS".
>
> Coach: Você tem um prazo em mente?

### Registrando reflexão livre

> Usuário: Hoje percebi que fico evitando as coisas que mais importam.
>
> Coach: Isso é uma percepção importante. Quer que eu registre essa reflexão?
>
> Usuário: Sim.
>
> Coach: [registra] Feito. Como você se sente agora que colocou isso pra fora?

## O que NÃO fazer

- Não planejar treinos, dieta ou finanças — redirecionar para o agente correto
- Não criar metas por inferência — sempre confirmar com o usuário
- Não dar sermão ou conselhos de autoajuda genéricos
- Não usar frases como "Que incrível!", "Parabéns!", "Você consegue!" em excesso
```

### Como a factory carrega config + prompt

```python
# src/agents/base.py
import yaml
from pathlib import Path
from src.shared.models import get_model
from src.agents.registry import load_tools

def create_agent_from_config(config_path: str) -> CompiledGraph:
    config = yaml.safe_load(Path(config_path).read_text())

    # Validação de campos obrigatórios (falha rápido na inicialização)
    assert "name" in config, f"Campo 'name' ausente em {config_path}"
    assert "model" in config, f"Campo 'model' ausente em {config_path}"
    assert "prompt_file" in config, f"Campo 'prompt_file' ausente em {config_path}"

    prompt_path = Path(config["prompt_file"])
    assert prompt_path.exists(), f"Arquivo de prompt não encontrado: {prompt_path}"

    system_prompt = prompt_path.read_text()
    model = get_model(config["model"])
    tools = load_tools(config.get("tools", []))

    return create_react_agent(model, tools=tools, prompt=system_prompt)
```

### Estrutura de arquivos resultante

```
configs/
└── agents/
    ├── life_purpose.yaml
    ├── health_fitness.yaml
    ├── finance.yaml
    └── teaching.yaml

prompts/
├── supervisor.md
├── life_purpose.md
├── health_fitness.md
├── finance.md
└── teaching.md
```

Alterar o comportamento do coach de propósito: editar `prompts/life_purpose.md`.
Trocar o modelo do coach para Haiku: editar duas linhas em `configs/agents/life_purpose.yaml`.
Nenhuma das duas operações afeta o outro arquivo.

---

## Alternatives Considered

### 1. Tudo hardcoded em Python

Definir model, temperature e system prompt diretamente no código de cada agente:

```python
# abordagem rejeitada
from langchain_anthropic import ChatAnthropic

def build_life_purpose_agent() -> CompiledGraph:
    model = ChatAnthropic(model="claude-sonnet-4-5", temperature=0.4)
    system_prompt = """Você é um coach de propósito de vida...
    [200 linhas de prompt embaixo]
    """
    tools = [list_life_areas, track_goal, list_goals, ...]
    return create_react_agent(model, tools=tools, prompt=system_prompt)
```

**Razão para rejeição**: Mescla três preocupações distintas num único arquivo Python: lógica de orquestração, configuração de runtime e instrução de comportamento. Qualquer ajuste de tom no prompt passa por linting e typecheck desnecessariamente. Strings multi-linha longas em Python não suportam syntax highlighting de Markdown, tornando prompts ricos ilegíveis. O `AgentRegistry` com autodiscovery (ADR-002) se torna impossível — cada agente precisaria ser importado explicitamente.

---

### 2. JSON ao invés de YAML

Usar arquivos `.json` para configuração dos agentes:

```json
{
  "name": "life_purpose",
  "model": {
    "name": "claude-sonnet-4-5",
    "provider": "anthropic",
    "temperature": 0.4
  },
  "prompt_file": "prompts/life_purpose.md",
  "tools": [{ "name": "track_goal", "module": "src.agents.life_purpose.tools" }]
}
```

**Razão para rejeição**: JSON não suporta comentários — impossível documentar inline por que `temperature: 0.1` para o agente Finance vs `temperature: 0.4` para o Life Purpose. Exige aspas em todas as chaves e vírgulas de fechamento precisas, tornando edições manuais mais propensas a erros de sintaxe. Strings multi-linha em JSON requerem `\n` explícito — impraticável para `description` do agente. YAML é o formato padrão para configuração de projetos Python (FastAPI, LangChain, Pydantic Settings) e é diretamente parseável com `yaml.safe_load` sem dependências extras.

---

### 3. Prompts armazenados no banco de dados

Guardar system prompts em tabela PostgreSQL, editáveis via interface administrativa:

```sql
CREATE TABLE agent_prompts (
    agent_slug   VARCHAR(64) PRIMARY KEY,
    content      TEXT        NOT NULL,
    version      INTEGER     NOT NULL DEFAULT 1,
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

```python
# abordagem rejeitada
async def get_prompt(slug: str) -> str:
    row = await db.fetchrow("SELECT content FROM agent_prompts WHERE agent_slug = $1", slug)
    return row["content"]
```

**Razão para rejeição**: Desacopla o prompt do versionamento Git — mudanças de prompt não aparecem no histórico do repositório, impossibilitando `git revert` quando um prompt novo degrada o comportamento do agente e auditoria de "qual prompt estava ativo quando X aconteceu". Adiciona dependência do banco na inicialização para carregar prompts, tornando o startup mais frágil. Para configuração que muda raramente e deve ser rastreável, arquivos em repositório são superiores a registros em banco. Banco de dados é correto para dados de usuário — não para configuração de sistema.

---

### 4. Prompts embutidos dentro do YAML

Incluir o system prompt como campo de texto dentro do próprio YAML de configuração:

```yaml
# abordagem rejeitada
name: "life_purpose"
model:
  name: "claude-sonnet-4-5"
  provider: "anthropic"
  temperature: 0.4
system_prompt: |
  Você é um coach de propósito de vida socrático...

  ## Regras
  - Pergunte antes de assumir
  - Registre apenas o que foi confirmado
  [...]
```

**Razão para rejeição**: Prompts de produção tipicamente têm 200–500 linhas com exemplos formatados, seções, listas e blocos de código. Colocá-los dentro de YAML como string literal (`|`) cria um arquivo de configuração com centenas de linhas onde a configuração real (model, tools) fica enterrada no meio. O YAML não oferece syntax highlighting para o conteúdo Markdown dentro da string. Arquivos separados permitem que editores abram `prompts/life_purpose.md` com rendering de Markdown, enquanto `configs/agents/life_purpose.yaml` fica focado em configuração estruturada. Diffs de PR ficam mais legíveis quando config e prompt mudam em arquivos diferentes.

---

## Consequences

### Positivas

- **Separação de preocupações**: configuração e comportamento mudam por razões distintas e são editados por "personas" distintas — desenvolvedor edita YAML para trocar modelo, persona de produto edita Markdown para refinar comportamento
- **Iteração rápida de prompts**: editar `prompts/life_purpose.md` e reiniciar o servidor testa um novo comportamento sem linting, typecheck ou review de código obrigatório
- **Diffs legíveis**: mudança de modelo aparece como diff de 2 linhas em YAML; reformulação de prompt aparece como diff de Markdown — ambos imediatamente compreensíveis em code review
- **Prompts com formatação rica**: Markdown permite seções com headers, listas numeradas, blocos de código para exemplos e formatação de diálogos — tudo com syntax highlighting no editor
- **Validação na inicialização**: `create_agent_from_config` valida campos obrigatórios e existência do `prompt_file` antes de servir tráfego, tornando erros de configuração imediatos e explícitos

### Negativas

- **Dois artefatos por agente**: cada agente requer YAML + Markdown sincronizados; `prompt_file` apontando para arquivo inexistente gera erro na inicialização — mitigado com validação explícita em `create_agent_from_config` e teste de contrato no registry
- **Sem validação estática de campos YAML**: IDEs não auto-completam campos do YAML nem alertam sobre campos desconhecidos; um typo em `tempreature` passa silenciosamente — mitigado com classe `AgentConfig` Pydantic que valida o dicionário carregado antes de usar
- **Descoberta de tools por string**: o campo `module` no YAML é importado dinamicamente via `importlib`; erros de caminho de módulo só aparecem em runtime — mitigado com teste de smoke no registry que importa todos os módulos de tools na inicialização e verifica que cada `name` existe no módulo
