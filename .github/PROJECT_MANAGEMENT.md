# GitHub Project Management Kit

Kit reutilizável para gerenciamento de tasks via GitHub Issues + Projects + Claude Code.

## O que inclui

| Arquivo | Função |
|---------|--------|
| `.github/ISSUE_TEMPLATE/feature.yml` | Template estruturado para features |
| `.github/ISSUE_TEMPLATE/bug.yml` | Template estruturado para bugs |
| `.github/ISSUE_TEMPLATE/idea.yml` | Template leve para ideias futuras |
| `.github/ISSUE_TEMPLATE/config.yml` | Desabilita issues sem template |
| `.github/scripts/setup-labels.sh` | Script para criar/atualizar labels |
| `.claude/agents/task-creator.md` | Subagent que cria issues via Claude Code |

## Setup em um novo projeto

```bash
# 1. Copiar templates (de dentro do repo fonte)
cp -r .github/ISSUE_TEMPLATE /path/to/new-project/.github/ISSUE_TEMPLATE
cp .github/scripts/setup-labels.sh /path/to/new-project/.github/scripts/

# 2. Copiar o subagent
cp .claude/agents/task-creator.md /path/to/new-project/.claude/agents/

# 3. Configurar labels no GitHub
cd /path/to/new-project
bash .github/scripts/setup-labels.sh

# 4. Criar GitHub Project board (manual ou via gh CLI)
gh project create --owner @me --title "New Project Board"
```

## Customização por projeto

- **Labels de área**: Editar `setup-labels.sh` seção "Agent/Area" para os módulos do novo projeto
- **Templates**: Ajustar campos em `ISSUE_TEMPLATE/*.yml` se o projeto tiver necessidades diferentes
- **Task creator agent**: Atualizar referência ao `CLAUDE.md` se o arquivo de contexto tiver outro nome

## Workflow

```
Ideia crua → task-creator agent → Issue documentada → Board (Backlog → Ready → In Progress → Done)
```

### Via Claude Code
```
Use the task-creator agent to create a task for: [descrição]
```

### Via Claude.ai (com GitHub MCP)
```
Crie uma task no projeto life-os para: [descrição]
```
