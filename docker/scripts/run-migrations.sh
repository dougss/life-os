#!/usr/bin/env bash
# docker/scripts/run-migrations.sh
#
# Executa as migrations SQL do Life OS em ordem, com idempotência.
# Funciona localmente (psql direto) ou dentro de container Docker.
#
# Uso:
#   DATABASE_URI=postgresql://user:pass@localhost:5432/life_os ./docker/scripts/run-migrations.sh
#
# Variáveis de ambiente:
#   DATABASE_URI  — Connection string PostgreSQL (obrigatória)
#   MAX_RETRIES   — Máximo de tentativas para o PostgreSQL ficar pronto (default: 30)
#   RETRY_DELAY   — Segundos entre tentativas (default: 2)

set -euo pipefail

# -----------------------------------------------------------------------------
# Configuração
# -----------------------------------------------------------------------------
DATABASE_URI="${DATABASE_URI:?DATABASE_URI is required}"
MAX_RETRIES="${MAX_RETRIES:-30}"
RETRY_DELAY="${RETRY_DELAY:-2}"

# Diretório de migrations relativo à raiz do projeto
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
MIGRATIONS_DIR="${PROJECT_ROOT}/migrations"

# Migrations em ordem — adicionar novas aqui
MIGRATIONS=(
  "001:${MIGRATIONS_DIR}/001_core_tables.sql"
  "002:${MIGRATIONS_DIR}/002_life_purpose_tables.sql"
  "003:${MIGRATIONS_DIR}/003_health_fitness_tables.sql"
  "004:${MIGRATIONS_DIR}/004_finance_tables.sql"
  "005:${MIGRATIONS_DIR}/005_teaching_tables.sql"
  "006:${MIGRATIONS_DIR}/006_seed_data.sql"
  "007:${MIGRATIONS_DIR}/007_fix_memories_constraint.sql"
)

# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------
log() {
  echo "[$(date '+%Y-%m-%dT%H:%M:%S')] $*"
}

log_ok()   { log "  ✓ $*"; }
log_skip() { log "  → $* (já aplicada, pulando)"; }
log_err()  { log "  ✗ ERROR: $*" >&2; }

psql_cmd() {
  psql "${DATABASE_URI}" --no-psqlrc --quiet "$@"
}

# -----------------------------------------------------------------------------
# 1. Aguardar PostgreSQL estar pronto
# -----------------------------------------------------------------------------
log "Aguardando PostgreSQL..."

attempt=0
until psql_cmd --command="SELECT 1" > /dev/null 2>&1; do
  attempt=$((attempt + 1))
  if [[ ${attempt} -ge ${MAX_RETRIES} ]]; then
    log_err "PostgreSQL não respondeu após ${MAX_RETRIES} tentativas."
    exit 1
  fi
  log "  tentativa ${attempt}/${MAX_RETRIES} — aguardando ${RETRY_DELAY}s..."
  sleep "${RETRY_DELAY}"
done

log_ok "PostgreSQL disponível."

# -----------------------------------------------------------------------------
# 2. Criar extensões necessárias
# -----------------------------------------------------------------------------
log "Criando extensões (pgvector, uuid-ossp)..."

psql_cmd <<'SQL'
CREATE EXTENSION IF NOT EXISTS vector;       -- pgvector: nome correto da extensão
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
SQL

log_ok "Extensões prontas."

# -----------------------------------------------------------------------------
# 3. Garantir tabela de controle de migrations (idempotente)
# -----------------------------------------------------------------------------
log "Verificando tabela schema_migrations..."

psql_cmd <<'SQL'
CREATE TABLE IF NOT EXISTS schema_migrations (
    version    VARCHAR(16)  PRIMARY KEY,
    applied_at TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
SQL

log_ok "schema_migrations pronta."

# -----------------------------------------------------------------------------
# 4. Executar migrations em ordem
# -----------------------------------------------------------------------------
log "Iniciando execução das migrations..."

migration_errors=0

for entry in "${MIGRATIONS[@]}"; do
  version="${entry%%:*}"
  filepath="${entry#*:}"
  filename="$(basename "${filepath}")"

  # Verificar se já foi aplicada
  already_applied=$(psql_cmd --tuples-only --no-align \
    --command="SELECT COUNT(*) FROM schema_migrations WHERE version = '${version}'")

  if [[ "${already_applied}" -gt 0 ]]; then
    log_skip "${filename}"
    continue
  fi

  # Verificar se o arquivo existe
  if [[ ! -f "${filepath}" ]]; then
    log_err "Arquivo não encontrado: ${filepath}"
    migration_errors=$((migration_errors + 1))
    continue
  fi

  log "Aplicando ${filename}..."

  # Executar migration dentro de uma transação
  if psql_cmd \
    --single-transaction \
    --file="${filepath}" \
    --variable=ON_ERROR_STOP=1; then

    # Registrar versão após sucesso
    psql_cmd --command="INSERT INTO schema_migrations (version) VALUES ('${version}')"
    log_ok "${filename} aplicada."
  else
    log_err "Falha ao executar ${filename}."
    migration_errors=$((migration_errors + 1))
    # set -e está ativo; se --single-transaction falhou, psql já fez rollback.
    # Continuar para logar outras falhas antes de sair.
  fi
done

# -----------------------------------------------------------------------------
# 5. Resultado final
# -----------------------------------------------------------------------------
if [[ ${migration_errors} -gt 0 ]]; then
  log_err "${migration_errors} migration(s) falharam."
  exit 1
fi

log "Todas as migrations aplicadas com sucesso."
exit 0
