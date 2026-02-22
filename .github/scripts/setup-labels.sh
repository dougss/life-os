#!/usr/bin/env bash
# Setup GitHub labels for project management.
# Usage: bash .github/scripts/setup-labels.sh [owner/repo]
# If no repo is given, uses the current git remote origin.
#
# Requires: gh CLI authenticated
# Scalable: Copy this script to any repo and run it.

set -euo pipefail

REPO="${1:-$(gh repo view --json nameWithOwner -q .nameWithOwner 2>/dev/null || echo '')}"

if [[ -z "$REPO" ]]; then
  echo "❌ Could not detect repo. Pass owner/repo as argument or run inside a git repo."
  exit 1
fi

echo "🏷️  Setting up labels for $REPO..."

# Helper: create or update label
ensure_label() {
  local name="$1" color="$2" description="$3"
  if gh label list --repo "$REPO" --json name -q ".[].name" | grep -qx "$name"; then
    gh label edit "$name" --repo "$REPO" --color "$color" --description "$description" 2>/dev/null || true
  else
    gh label create "$name" --repo "$REPO" --color "$color" --description "$description"
  fi
}

# === Type ===
ensure_label "feature"       "0075ca" "Nova funcionalidade"
ensure_label "bug"           "d73a4a" "Algo não funciona"
ensure_label "idea"          "c5def5" "Ideia para o futuro"
ensure_label "refactor"      "e4e669" "Melhoria interna sem mudança de comportamento"
ensure_label "docs"          "0e8a16" "Documentação"
ensure_label "infra"         "f9d0c4" "Docker, CI, deploy, config"

# === Priority ===
ensure_label "P0-critical"   "b60205" "Bloqueia uso do sistema"
ensure_label "P1-high"       "ff6600" "Próximo sprint"
ensure_label "P2-medium"     "fbca04" "Backlog ativo"
ensure_label "P3-low"        "c2e0c6" "Nice to have"
ensure_label "P4-idea"       "e6e6e6" "Ideia futura"

# === Complexity ===
ensure_label "XS"            "bfdadc" "< 1h"
ensure_label "S"             "c2e0c6" "1-3h"
ensure_label "M"             "fbca04" "3-8h"
ensure_label "L"             "ff6600" "1-2 dias"
ensure_label "XL"            "b60205" "3+ dias"

# === Status ===
ensure_label "triage"        "d876e3" "Precisa de análise"
ensure_label "backlog"       "e6e6e6" "No backlog, não priorizado"
ensure_label "ready"         "0e8a16" "Documentado e pronto para execução"
ensure_label "in-progress"   "0075ca" "Em desenvolvimento"
ensure_label "review"        "fbca04" "Aguardando review"
ensure_label "blocked"       "b60205" "Bloqueado por dependência"

# === Agent/Area ===
ensure_label "supervisor"    "5319e7" "Core / Supervisor"
ensure_label "life-purpose"  "1d76db" "Agente Life Purpose"
ensure_label "health-fitness" "006b75" "Agente Health & Fitness"
ensure_label "finance"       "0e8a16" "Agente Finance"
ensure_label "teaching"      "d4c5f9" "Agente Teaching"
ensure_label "frontend"      "bfd4f2" "Frontend / UI"

echo "✅ Labels configured for $REPO"
