#!/usr/bin/env bash
# Simulator backend plus the Vite dev server. No car required.
set -euo pipefail
cd "$(dirname "$0")/.."
export OBD2APP_MODE="${OBD2APP_MODE:-sim}"
export OBD2APP_SIM_CLASS="${OBD2APP_SIM_CLASS:-ford_maverick_2024_hybrid}"
export OBD2APP_SIM_SCENARIO="${OBD2APP_SIM_SCENARIO:-city_loop}"
uv run uvicorn obd2app.main:app --host 127.0.0.1 --port 8000 --reload &
back=$!
trap 'kill $back' EXIT
(cd web && npm run dev)
