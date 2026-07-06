#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKUP_DIR="${ROOT_DIR}/backups"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
OUTPUT="${BACKUP_DIR}/lore_${TIMESTAMP}.sql"

mkdir -p "${BACKUP_DIR}"

if [[ -f "${ROOT_DIR}/.env" ]]; then
  # shellcheck disable=SC1091
  source "${ROOT_DIR}/.env"
fi

DATABASE_URL="${DATABASE_URL:-postgresql://lore:lore@localhost:5432/lore}"

pg_dump "${DATABASE_URL}" > "${OUTPUT}"
echo "Backup written to ${OUTPUT}"
