#!/usr/bin/env bash
# Creates deploy/secrets/ with a random Neo4j password. Run once on the server.
set -euo pipefail
cd "$(dirname "$0")"
umask 077
mkdir -p secrets
if [[ -s secrets/neo4j_password ]]; then
  echo "secrets/neo4j_password exists, leaving it alone"; exit 0
fi
pw=$(openssl rand -base64 32 | tr -d '/+=' | cut -c1-32)
printf '%s' "$pw" > secrets/neo4j_password
printf 'neo4j/%s' "$pw" > secrets/neo4j_auth
# The directory stays private (700). The files must be readable inside the
# containers, which run as non-root users, and compose bind-mounts them as is.
chmod 700 secrets
chmod 444 secrets/neo4j_password secrets/neo4j_auth
echo "created secrets/neo4j_password and secrets/neo4j_auth"
