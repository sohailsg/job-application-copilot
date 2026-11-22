#!/bin/sh
# Imports every workflow in n8n/workflows into the running n8n (same id = update). Run from the repository root.
# Workflow files hold no secrets: the HMAC secret is read at run time from /run/secrets inside the container.
set -eu
cd "$(dirname "$0")/.."
docker compose exec -T n8n n8n import:workflow --separate --input=/data/workflows
docker compose exec -T n8n n8n list:workflow
