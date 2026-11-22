#!/bin/sh
# Fails if any pinned image tag does not exist, so a wrong tag is caught before the first `up`.
set -eu
for img in \
  pgvector/pgvector:0.8.1-pg16 \
  camunda/camunda:8.10.5 \
  docker.n8n.io/n8nio/n8n:1.110.1 \
  ollama/ollama:0.12.0 \
  clamav/clamav:1.4 \
  python:3.11-slim-bookworm node:20.20.1-bookworm-slim ; do
  docker manifest inspect "$img" >/dev/null 2>&1 || { echo "MISSING TAG: $img"; exit 1; }
  echo "ok $img"
done
docker compose config -q && echo "compose file valid"
