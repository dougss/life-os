#!/usr/bin/env bash
# Uso: bash docker/scripts/backup.sh
# Gera backup em backups/life_os_YYYY-MM-DD_HH-MM-SS.sql.gz

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
source "${PROJECT_ROOT}/.env" 2>/dev/null || true

BACKUP_DIR="${PROJECT_ROOT}/backups"
mkdir -p "${BACKUP_DIR}"

TIMESTAMP=$(date +%Y-%m-%d_%H-%M-%S)
FILENAME="life_os_${TIMESTAMP}.sql.gz"

echo "Backing up ${POSTGRES_DB:-life_os} → ${BACKUP_DIR}/${FILENAME}..."

docker exec life-os-db pg_dump \
  -U "${POSTGRES_USER:-life_os}" \
  -d "${POSTGRES_DB:-life_os}" \
  --clean --if-exists \
  | gzip > "${BACKUP_DIR}/${FILENAME}"

# Manter apenas os últimos 30 backups
ls -t "${BACKUP_DIR}"/life_os_*.sql.gz 2>/dev/null | tail -n +31 | xargs rm -f 2>/dev/null || true

echo "✓ Backup completo: ${FILENAME} ($(du -h "${BACKUP_DIR}/${FILENAME}" | cut -f1))"
