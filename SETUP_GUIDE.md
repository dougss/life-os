# 🚀 Life OS — Guia de Setup Inicial

## Pré-requisitos

- Git instalado
- Claude Code instalado (`npm install -g @anthropic-ai/claude-code` ou via curl)
- Docker Desktop instalado e rodando
- Node.js 20+ (para frontend)
- Python 3.12+ (para desenvolvimento local)

---

## Passo 1: Criar o projeto e inicializar Git

```bash
# Criar diretório do projeto (escolha onde quiser)
mkdir -p ~/projects/life-os
cd ~/projects/life-os

# Inicializar git
git init
git branch -M main
```

## Passo 2: Copiar o CLAUDE.md

Copie o arquivo `CLAUDE.md` gerado para a raiz do projeto:

```bash
# O CLAUDE.md já foi gerado — copie para ~/projects/life-os/CLAUDE.md
```

## Passo 3: Criar estrutura de diretórios

```bash
# Estrutura principal
mkdir -p src/{agents/{life_purpose,health_fitness,finance,teaching},supervisor,shared,api}
mkdir -p configs/agents
mkdir -p prompts
mkdir -p migrations
mkdir -p tests/{unit/agents,integration}
mkdir -p frontend
mkdir -p docker
mkdir -p docs/{adr,architecture,specs,api}

# Criar __init__.py para packages Python
touch src/__init__.py
touch src/agents/__init__.py
touch src/agents/life_purpose/__init__.py
touch src/agents/health_fitness/__init__.py
touch src/agents/finance/__init__.py
touch src/agents/teaching/__init__.py
touch src/supervisor/__init__.py
touch src/shared/__init__.py
touch src/api/__init__.py
touch tests/__init__.py
touch tests/unit/__init__.py
touch tests/unit/agents/__init__.py
touch tests/integration/__init__.py
```

## Passo 4: Criar .gitignore

```bash
cat > .gitignore << 'EOF'
# Python
__pycache__/
*.py[cod]
*.egg-info/
dist/
.eggs/
.venv/
venv/

# Environment
.env
.env.local

# IDE
.vscode/
.idea/
*.swp

# OS
.DS_Store
Thumbs.db

# Docker
docker/data/

# Node
node_modules/
.next/

# Test
.coverage
htmlcov/
.pytest_cache/
EOF
```

## Passo 5: Criar .env.example

```bash
cat > .env.example << 'EOF'
# LLM Providers
ANTHROPIC_API_KEY=sk-ant-...
OPENAI_API_KEY=sk-...

# Database
POSTGRES_USER=life_os
POSTGRES_PASSWORD=changeme_please
POSTGRES_DB=life_os
DATABASE_URI=postgresql://life_os:changeme_please@localhost:5432/life_os

# Redis
REDIS_URI=redis://localhost:6379/0

# Ollama (rodando nativo no host)
OLLAMA_BASE_URL=http://host.docker.internal:11434

# App
APP_ENV=development
LOG_LEVEL=DEBUG
EOF
```

```bash
# Copiar para .env real e preencher com suas keys
cp .env.example .env
# EDITE o .env com suas API keys reais
```

## Passo 6: Instalar plugins do Claude Code

### everything-claude-code (recomendado)

```bash
# Instalar o plugin completo
claude plugins install https://github.com/affaan-m/everything-claude-code

# Isso adiciona automaticamente:
# - Agentes: architect, tdd, python-reviewer, database-reviewer
# - Skills: backend-patterns, testing
# - Comandos: /plan, /tdd, /review
```

> **Nota**: Se o comando acima não funcionar (a API de plugins pode variar), 
> você pode clonar e copiar manualmente os arquivos de configuração:

```bash
# Alternativa manual
git clone https://github.com/affaan-m/everything-claude-code /tmp/ecc
# Copiar os agents, skills e rules que interessam para .claude/ do projeto
mkdir -p .claude
cp -r /tmp/ecc/.claude/* .claude/
rm -rf /tmp/ecc
```

## Passo 7: Primeiro commit

```bash
git add .
git commit -m "docs: initial project structure with CLAUDE.md"
```

## Passo 8: Abrir Claude Code e começar a Fase 1

```bash
cd ~/projects/life-os
claude
```

### No Claude Code, use estes prompts na sequência:

**Prompt 1 — Validar setup:**
```
Leia o CLAUDE.md e confirme que entendeu a arquitetura do projeto Life OS.
Liste as 6 fases e em qual estamos.
```

**Prompt 2 — ADR-001:**
```
Estamos na Fase 1. Crie o ADR-001 em docs/adr/001-supervisor-agents-as-tools.md 
usando o formato MADR (Markdown Any Decision Records). 

A decisão é usar o padrão supervisor com agentes-como-ferramentas ao invés 
do pacote langgraph-supervisor. Baseie-se no CLAUDE.md para o contexto.

Formato MADR:
- Título
- Status (accepted)
- Context (por que essa decisão foi necessária)
- Decision (o que decidimos)  
- Alternatives considered (o que mais avaliamos)
- Consequences (impactos positivos e negativos)
```

**Prompt 3 — Demais ADRs (repita para cada):**
```
Crie o ADR-00X em docs/adr/00X-<nome>.md seguindo o mesmo formato MADR.
```

Os 8 ADRs a criar:
1. `001-supervisor-agents-as-tools.md`
2. `002-monorepo-agent-registry.md`
3. `003-provider-agnostic-init-chat-model.md`
4. `004-ollama-native-not-docker.md`
5. `005-postgresql-pgvector-unified.md`
6. `006-testing-pyramid-llm.md`
7. `007-yaml-config-md-prompts.md`
8. `008-nextjs-assistant-ui-frontend.md`

**Prompt 4 — Schema SQL:**
```
Crie o migration 001_core_tables.sql em migrations/ com as tabelas core 
do sistema (users, agents, conversations, messages, memories, embeddings, 
ai_interactions). Siga as convenções do CLAUDE.md. Inclua CREATE EXTENSION 
para pgvector e uuid-ossp.
```

**Prompt 5 — Specs dos agentes:**
```
Crie a spec do agente Life Purpose em docs/specs/agent-life-purpose.md.
Inclua: propósito, persona, ferramentas (com input/output), 
comportamentos esperados, exemplos de interação, e tabelas de domínio.
```

---

## Critérios de conclusão da Fase 1

Antes de avançar para a Fase 2, confirme que tem:

- [ ] CLAUDE.md na raiz do projeto
- [ ] 8 ADRs em docs/adr/
- [ ] 3 diagramas C4 em docs/architecture/ (Mermaid)
- [ ] 4 specs de agentes em docs/specs/
- [ ] Schema SQL completo em migrations/ (5 arquivos)
- [ ] Contrato API em docs/api/openapi.yaml
- [ ] Todos os arquivos commitados no git

**Só avance para a Fase 2 quando TODOS os items acima estiverem ✅**

---

## Dicas para não se perder

1. **Uma tarefa por vez** — Não tente criar múltiplos artefatos em um prompt
2. **Valide antes de avançar** — Releia cada ADR e schema antes de commitar
3. **Commits frequentes** — Commite após cada artefato concluído
4. **Use branches** — `git checkout -b fase-1/adrs`, `git checkout -b fase-1/schema`
5. **Se perder, volte ao CLAUDE.md** — Ele é o norte do projeto
