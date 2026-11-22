#!/bin/sh
# Deploys the executable BPMN copies in build/bpmn to the local Camunda engine (TDD 4.8).
# Run scripts/prepare_bpmn.py first. Run from the repository root.
set -eu
cd "$(dirname "$0")/.."
pw="$(tr -d '\r\n' < secrets/camunda_worker_password.txt)"
set --
for f in build/bpmn/*.bpmn bpmn_diag/*.bpmn; do
  [ -f "$f" ] || { echo "no files in build/bpmn; run scripts/prepare_bpmn.py"; exit 1; }
  set -- "$@" -F "resources=@$f"
done
curl -fsS -u "copilot-worker:$pw" "$@" http://localhost:8080/v2/deployments
echo
