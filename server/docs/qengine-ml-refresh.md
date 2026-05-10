# Q-engine ML refresh workflow

Train and sanity-check the move regressor and direction classifier on **the same symbols** you trade (`SCAN_ASSETS` in `server/.env`). Models are consumed by [`../ml_scanner.py`](../ml_scanner.py) and [`../qengine/`](../qengine/).

## When to run

- After changing `SCAN_ASSETS`, `ML_LABEL_HORIZON`, or major strategy behavior.
- On a recurring schedule (for example weekly): stale models drift versus live microstructure.
- Before increasing live risk: always paper-trade after a refresh.

## Commands

From the **server** directory (virtualenv activated):

1. **Train** (uses Alpaca bar history; requires API keys):

   ```bash
   cd server
   source .venv/bin/activate
   python scripts/train_qengine_models.py
   ```

   Override symbols for a one-off run:

   ```bash
   python scripts/train_qengine_models.py --symbols BTC/USD,ETH/USD
   ```

2. **Backtest** (simple long-only benchmark on fetched bars):

   ```bash
   python scripts/backtest_qengine.py
   ```

   All assets in `SCAN_ASSETS`:

   ```bash
   python scripts/backtest_qengine.py --all
   ```

   Single symbol:

   ```bash
   python scripts/backtest_qengine.py --symbol BTC/USD
   ```

3. **Both** (train then backtest all `SCAN_ASSETS`):

   ```bash
   ./scripts/refresh_qengine_ml.sh
   ```

## Configuration tie-ins

- `ML_LABEL_HORIZON` — label horizon for training; align with how long positions typically stay open.
- `QENGINE_*` — see comments in [`../.env.example`](../.env.example) and descriptions on `Settings` in [`../config.py`](../config.py).

## Outputs

- Trained artifacts under the configured `ML_ARTIFACTS_DIR` (or default server data directory).
- Backtest prints JSON metrics per symbol (`--all`) or for the first asset (default).

## Disciplined schedule (recommended)

- **Weekly** (or after any change to `SCAN_ASSETS`, horizons, or major strategy logic): run `./scripts/refresh_qengine_ml.sh` from `server/` with venv active and keys in `.env`.
- **Before raising live `risk_pct`:** refresh, then **paper-trade** at least a few sessions so drift does not hit real money first.
- **Automation:** optional macOS LaunchAgent template [`../scripts/com.fiboflow.qengine.refresh.plist`](../scripts/com.fiboflow.qengine.refresh.plist) — edit `WorkingDirectory` / script paths, copy to `~/Library/LaunchAgents/`, `launchctl load`.
- **Culling weak strategies:** after you have enough closed trades, use [`oos-strategy-culling.md`](oos-strategy-culling.md) and `scripts/report_strategy_edge.py`.
