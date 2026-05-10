#!/usr/bin/env bash
# Train q-engine + direction models, then run backtests on SCAN_ASSETS (or --all).
# Usage: from repo root:  ./server/scripts/refresh_qengine_ml.sh
#     or from server/:      ./scripts/refresh_qengine_ml.sh
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
cd "$ROOT"
if [[ ! -f "config.py" ]]; then
  echo "Run this script from the server directory context (expected config.py in cwd)." >&2
  exit 1
fi
python scripts/train_qengine_models.py
python scripts/backtest_qengine.py --all
