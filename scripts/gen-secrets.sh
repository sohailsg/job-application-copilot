#!/bin/sh
# Creates one random secret per file in ./secrets. Existing files are kept, so it is safe to run again.
# Same result as gen-secrets.ps1. Hex only: safe inside SQL literals, URLs and basic-auth headers.
set -eu
dir="$(cd "$(dirname "$0")/.." && pwd)/secrets"
umask 077
mkdir -p "$dir"
for n in pg_superuser_password app_pg_password owner_pg_password n8n_pg_password camunda_pg_password \
         camunda_admin_password camunda_worker_password n8n_encryption_key hmac_secret; do
  f="$dir/$n.txt"
  [ -f "$f" ] && continue
  openssl rand -hex 32 | tr -d '\r\n' > "$f"
  echo "created $n"
done
