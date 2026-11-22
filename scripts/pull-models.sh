#!/bin/sh
# Makes sure the chat and embedding models are available to the Ollama container, then warms the chat model.
# On this host the container mounts the host model folder (OLLAMA_MODELS_DIR in .env), so normally nothing
# is downloaded. A missing model is pulled, which needs the egress override:
#   docker compose -f docker-compose.yml -f docker-compose.egress.yml up -d ollama
# Run from the repository root.
set -eu
cd "$(dirname "$0")/.."

env_value() { sed -n "s/^$1=//p" .env | tr -d '\r' | tail -n 1; }
CHAT_MODEL="${CHAT_MODEL:-$(env_value CHAT_MODEL)}"
EMBED_MODEL="${EMBED_MODEL:-$(env_value EMBED_MODEL)}"
CHAT_MODEL="${CHAT_MODEL:-qwen2.5:3b}"
EMBED_MODEL="${EMBED_MODEL:-nomic-embed-text}"

have="$(docker compose exec -T ollama ollama list | tr -d '\r')"
for m in "$CHAT_MODEL" "$EMBED_MODEL"; do
  if echo "$have" | awk '{print $1}' | grep -qx -e "$m" -e "$m:latest"; then
    echo "present $m"
  else
    echo "pulling $m (needs the egress override)"
    docker compose exec -T ollama ollama pull "$m"
  fi
done

echo "warming $CHAT_MODEL"
docker compose exec -T ollama ollama run "$CHAT_MODEL" "Reply with the single word ready." --keepalive 30m 2>/dev/null
docker compose exec -T ollama ollama ps
