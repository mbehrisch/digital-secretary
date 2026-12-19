#!/usr/bin/env bash
# Creates deploy/secrets/ with a random Neo4j password. Run once on the server.
set -euo pipefail
cd "$(dirname "$0")"
umask 077
mkdir -p secrets
if [[ ! -s secrets/neo4j_password ]]; then
  pw=$(openssl rand -base64 32 | tr -d '/+=' | cut -c1-32)
  printf '%s' "$pw" > secrets/neo4j_password
  printf 'neo4j/%s' "$pw" > secrets/neo4j_auth
fi
if [[ ! -s secrets/session_secret ]]; then
  openssl rand -base64 48 | tr -d '\n' > secrets/session_secret
fi
# The API key: ANTHROPIC_API_KEY=sk-ant-... ./init-secrets.sh (again later to replace it)
if [[ -n "${ANTHROPIC_API_KEY:-}" ]]; then
  rm -f secrets/anthropic_api_key
  printf '%s' "$ANTHROPIC_API_KEY" > secrets/anthropic_api_key
elif [[ ! -e secrets/anthropic_api_key ]]; then
  : > secrets/anthropic_api_key
  echo "no Anthropic API key yet: run ANTHROPIC_API_KEY=sk-ant-... $0" >&2
fi
if [[ ! -e secrets/gmail_token.json ]]; then
  printf '{}' > secrets/gmail_token.json
fi
# The directory stays private (700). The files must be readable inside the
# containers, which run as non-root users, and compose bind-mounts them as is.
chmod 700 secrets
chmod 444 secrets/*
echo "secrets ready in deploy/secrets/"
