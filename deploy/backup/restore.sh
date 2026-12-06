#!/usr/bin/env bash
# Restore the graph and the audit log from a backup date: ./restore.sh 2026-12-06
# Used for the restore test in M1 and the quarterly restore test after that.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; source .env; set +a
stamp=${1:?usage: restore.sh YYYY-MM-DD}
src=${RESTORE_FROM:-$NEXTCLOUD_BACKUP_DIR}
staging=${SECRETARY_BACKUP_STAGING:-/var/backups/secretary}
compose=(docker compose -f docker-compose.yml)

(cd "$src" && sha256sum -c "SHA256SUMS-$stamp" --ignore-missing) \
  || { echo "checksum mismatch, stopping"; exit 1; }
mkdir -p "$staging"
cp "$src/neo4j-$stamp.dump" "$staging/neo4j.dump"

"${compose[@]}" stop backend worker neo4j
"${compose[@]}" run --rm --no-deps --entrypoint neo4j-admin neo4j \
  database load neo4j --from-path=/backups --overwrite-destination=true
docker run --rm -v secretary_audit:/audit -v "$src":/in:ro alpine \
  sh -c "rm -rf /audit/* && tar -C /audit -xzf /in/audit-$stamp.tar.gz"
"${compose[@]}" up -d
echo "restored $stamp"
