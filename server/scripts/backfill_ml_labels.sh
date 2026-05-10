#!/usr/bin/env bash
# Daily ML label backfill + retrain wrapper. Designed to be run from cron or a
# macOS LaunchAgent (see scripts/com.fiboflow.ml.backfill.plist).
#
# Usage from repo root:
#     ./server/scripts/backfill_ml_labels.sh
#
# Customise via env:
#     ML_BACKFILL_DAYS=180 ML_BACKFILL_INCLUDE_WATCHLIST=1 \
#         ./server/scripts/backfill_ml_labels.sh
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
cd "$ROOT"
if [[ ! -f "config.py" ]]; then
  echo "Run this script with the server directory as the project root (config.py missing)." >&2
  exit 1
fi

DAYS="${ML_BACKFILL_DAYS:-120}"
EXTRA_ARGS=()
if [[ "${ML_BACKFILL_INCLUDE_WATCHLIST:-0}" == "1" ]]; then
  EXTRA_ARGS+=("--include-watchlist")
fi
if [[ -n "${ML_BACKFILL_SYMBOLS:-}" ]]; then
  EXTRA_ARGS+=("--symbols" "$ML_BACKFILL_SYMBOLS")
fi

python scripts/backfill_ml_labels.py --days "$DAYS" "${EXTRA_ARGS[@]}"
