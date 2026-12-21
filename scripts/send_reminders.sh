#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$SCRIPT_DIR"

COMPOSE_ARGS=(-f compose.yaml)
if [[ "${COMPOSE_OVERLAY:-0}" == "1" ]]; then
  COMPOSE_ARGS+=(-f compose.nas.yaml)
fi

docker compose "${COMPOSE_ARGS[@]}" exec -T app python app.py
