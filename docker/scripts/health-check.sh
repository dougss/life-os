#!/usr/bin/env bash
# docker/scripts/health-check.sh
#
# Verifica o estado de toda a infraestrutura do Life OS.
# Uso: bash docker/scripts/health-check.sh
# Exit code: 0 = tudo ok, 1 = alguma verificação falhou.

set -uo pipefail  # sem -e: cada check gerencia seu próprio erro

# =============================================================================
# Configuração
# =============================================================================
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

# Carrega .env se existir
if [[ -f "${PROJECT_ROOT}/.env" ]]; then
  set -a; source "${PROJECT_ROOT}/.env"; set +a
fi

PG_USER="${POSTGRES_USER:-life_os}"
PG_DB="${POSTGRES_DB:-life_os}"
PG_PORT="${POSTGRES_PORT:-5432}"
PG_PASS="${POSTGRES_PASSWORD:-}"

DB_CONTAINER="life-os-db"
REDIS_CONTAINER="life-os-redis"

# =============================================================================
# Helpers de output
# =============================================================================
W=40  # largura interna da caixa

_pad() {
  # _pad "texto" width  →  "texto          " (preenchido com espaços até width)
  local text="$1" width="$2"
  # strip escape codes para medir comprimento visual
  local visible
  visible=$(printf '%s' "$text" | sed 's/\x1b\[[0-9;]*m//g')
  local len=${#visible}
  local pad=$(( width - len ))
  printf '%s%*s' "$text" "$pad" ''
}

box_top()    { printf "╔%s╗\n" "$(printf '═%.0s' $(seq 1 $W))"; }
box_title()  { printf "║ %-*s ║\n" $(( W - 2 )) "$1"; }
box_div()    { printf "╠%s╣\n" "$(printf '═%.0s' $(seq 1 $W))"; }
box_bottom() { printf "╚%s╝\n" "$(printf '═%.0s' $(seq 1 $W))"; }

box_row() {
  # box_row "Label:" "mensagem" ok|fail
  local label="$1" msg="$2" state="$3"
  local icon
  if [[ "$state" == "ok" ]]; then
    icon="✅"
  else
    icon="❌"
  fi
  # ícone + espaço + mensagem
  local content="${icon} ${msg}"
  # comprimento visual: ícone emoji = 2 chars visualmente
  local visible_label
  visible_label=$(printf '%s' "$label" | sed 's/\x1b\[[0-9;]*m//g')
  local visible_content
  visible_content=$(printf '%s' "$content" | sed 's/\x1b\[[0-9;]*m//g; s/✅/OK/g; s/❌/XX/g')
  # largura disponível para msg após "║ label  msg ║"
  local inner=$(( W - 2 ))
  local label_len=${#visible_label}
  local content_len=${#visible_content}
  local total=$(( label_len + 1 + content_len ))
  local pad=$(( inner - total ))
  printf "║ %s %s%*s ║\n" "$label" "$content" "$pad" ''
}

# =============================================================================
# Checks individuais — cada função preenche as variáveis globais de resultado
# =============================================================================
failures=0

check() {
  # check label cmd_to_test msg_ok msg_fail hint_on_fail
  local label="$1" msg_ok="$2" msg_fail="$3" hint="$4"
  shift 4
  local output
  if output=$("$@" 2>&1); then
    ROWS+=("$(box_row "$label" "$msg_ok" ok)")
  else
    ROWS+=("$(box_row "$label" "$msg_fail" fail)")
    HINTS+=("  → ${label} ${hint}")
    failures=$(( failures + 1 ))
  fi
}

# Arrays para acumular linhas da tabela e hints
declare -a ROWS=()
declare -a HINTS=()

# --- 1. Docker daemon ---
check \
  "Docker:     " \
  "Running" \
  "Not running" \
  "Inicie o Docker Desktop ou 'sudo systemctl start docker'" \
  docker info --format '{{.ServerVersion}}'

# --- 2. Container PostgreSQL ---
check \
  "Postgres:   " \
  "Container up" \
  "Container down" \
  "Execute 'make up' para iniciar os containers" \
  docker inspect --format '{{.State.Status}}' "${DB_CONTAINER}"

# --- 3. Conexão PostgreSQL + versão ---
pg_exec() {
  PGPASSWORD="${PG_PASS}" docker exec "${DB_CONTAINER}" \
    psql -U "${PG_USER}" -d "${PG_DB}" --no-psqlrc --tuples-only --no-align -c "$1" 2>/dev/null
}

_pg_version() {
  local ver
  ver=$(PGPASSWORD="${PG_PASS}" docker exec "${DB_CONTAINER}" \
    psql -U "${PG_USER}" -d "${PG_DB}" --no-psqlrc --tuples-only --no-align \
    -c "SELECT split_part(version(), ' ', 2)" 2>/dev/null | tr -d ' ')
  [[ -n "$ver" ]] && echo "Connected (pg${ver%%.*})"
}

check \
  "Connection: " \
  "$(_pg_version 2>/dev/null || echo 'Connected')" \
  "Cannot connect" \
  "Verifique se o container está saudável: 'make logs-db'" \
  pg_exec "SELECT 1"

# --- 4. pgvector ---
_pgvector_version() {
  pg_exec "SELECT default_version FROM pg_available_extensions WHERE name = 'vector'" \
    2>/dev/null | tr -d ' '
}

check \
  "pgvector:   " \
  "Installed (v$(_pgvector_version 2>/dev/null || echo '?'))" \
  "Not installed" \
  "Verifique a imagem Docker: deve ser pgvector/pgvector:pg16" \
  pg_exec "SELECT 1 FROM pg_extension WHERE extname = 'vector'"

# --- 5. Tabelas públicas ---
_table_count() {
  pg_exec "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE'" \
    2>/dev/null | tr -d ' '
}

_check_tables() {
  local n
  n=$(_table_count 2>/dev/null)
  [[ -n "$n" && "$n" -gt 0 ]]
}

check \
  "Tables:     " \
  "$(_table_count 2>/dev/null || echo '?') tables found" \
  "No tables found" \
  "Execute 'make db-migrate' para criar o schema" \
  _check_tables

# --- 6. Seed data ---
_seed_counts() {
  local agents users
  agents=$(pg_exec "SELECT count(*) FROM agents"       2>/dev/null | tr -d ' ')
  users=$( pg_exec "SELECT count(*) FROM users"        2>/dev/null | tr -d ' ')
  echo "${agents:-0} agents, ${users:-0} user"
}

_check_seed() {
  local agents
  agents=$(pg_exec "SELECT count(*) FROM agents" 2>/dev/null | tr -d ' ')
  [[ -n "$agents" && "$agents" -gt 0 ]]
}

check \
  "Seed data:  " \
  "$(_seed_counts 2>/dev/null || echo '? agents, ? users')" \
  "No seed data" \
  "Execute 'make db-migrate' (inclui migration 006_seed_data.sql)" \
  _check_seed

# --- 7. Container Redis ---
check \
  "Redis:      " \
  "Container up" \
  "Container down" \
  "Execute 'make up' para iniciar os containers" \
  docker inspect --format '{{.State.Status}}' "${REDIS_CONTAINER}"

# --- 8. Conexão Redis ---
check \
  "Redis ping: " \
  "PONG" \
  "No response" \
  "Verifique os logs: 'make logs'" \
  docker exec "${REDIS_CONTAINER}" redis-cli ping

# =============================================================================
# Output — caixa final
# =============================================================================
echo ""
box_top
box_title "  Life OS — Health Check"
box_div

for row in "${ROWS[@]}"; do
  printf '%s\n' "$row"
done

box_div

if [[ "$failures" -eq 0 ]]; then
  box_title "  Status: ✅ ALL SYSTEMS OPERATIONAL"
else
  box_title "  Status: ❌ ${failures} CHECK(S) FAILED"
fi

box_bottom

# Hints para checks que falharam
if [[ ${#HINTS[@]} -gt 0 ]]; then
  echo ""
  echo "Sugestões de correção:"
  for hint in "${HINTS[@]}"; do
    echo "$hint"
  done
fi

echo ""

exit $(( failures > 0 ? 1 : 0 ))
