#!/usr/bin/env bash
# Nightly backup, run on the host by secretary-backup.timer (03:30).
# Neo4j Community has no online backup, so: stop neo4j, dump, start again.
# The dump and the audit log are then copied into the Nextcloud folder, which
# Nextcloud's own daily backup picks up. Originals already live in Nextcloud.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; source .env; set +a

stamp=$(date +%Y-%m-%d)
staging=${SECRETARY_BACKUP_STAGING:-/var/backups/secretary}
target=${NEXTCLOUD_BACKUP_DIR:?set NEXTCLOUD_BACKUP_DIR in deploy/.env}
keep_days=${BACKUP_KEEP_DAYS:-30}
compose=(docker compose -f docker-compose.yml)

mkdir -p "$staging" "$target"
trap '"${compose[@]}" start neo4j backend >/dev/null 2>&1 || true' EXIT

"${compose[@]}" stop backend neo4j
"${compose[@]}" run --rm --no-deps --entrypoint neo4j-admin neo4j \
  database dump neo4j --to-path=/backups --overwrite-destination=true
mv "$staging/neo4j.dump" "$staging/neo4j-$stamp.dump"
"${compose[@]}" start neo4j backend
trap - EXIT

# audit log: copy the volume's JSONL files
docker run --rm -v secretary_audit:/audit:ro -v "$staging":/out alpine \
  sh -c "tar -C /audit -czf /out/audit-$stamp.tar.gz ."

sha256sum "$staging/neo4j-$stamp.dump" "$staging/audit-$stamp.tar.gz" > "$staging/SHA256SUMS-$stamp"
cp "$staging/neo4j-$stamp.dump" "$staging/audit-$stamp.tar.gz" "$staging/SHA256SUMS-$stamp" "$target/"
find "$staging" "$target" -maxdepth 1 -type f -mtime +"$keep_days" \
  \( -name 'neo4j-*.dump' -o -name 'audit-*.tar.gz' -o -name 'SHA256SUMS-*' \) -delete

# Let Nextcloud index the new files (skip if occ is not on this host)
if [[ -n "${NEXTCLOUD_OCC:-}" ]]; then $NEXTCLOUD_OCC files:scan --path="${NEXTCLOUD_SCAN_PATH:-}" >/dev/null; fi
# Tell the app: the Today screen shows when the last backup succeeded.
docker run --rm -v secretary_audit:/audit alpine \
  sh -c "printf '{\"date\": \"%s\", \"done_at\": \"%s\"}\n' '$stamp' \"\$(date -u +%Y-%m-%dT%H:%M:%SZ)\" > /audit/backup-status.json"
echo "backup $stamp done"
