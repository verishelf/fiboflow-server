# Out-of-sample discipline and strategy culling

## Q-engine schedule

1. **Train + backtest** on a fixed cadence (e.g. weekly) using the same symbols you trade—see [`qengine-ml-refresh.md`](qengine-ml-refresh.md).
2. **Do not** promote a model based only on in-sample fit; use the script’s walk-forward / held-out behavior and live paper behavior after refresh.
3. **macOS automation:** edit paths in [`../scripts/com.fiboflow.qengine.refresh.plist`](../scripts/com.fiboflow.qengine.refresh.plist), install under `~/Library/LaunchAgents/`, and `launchctl load` it (same pattern as `com.fiboflow.ml.backfill.plist`).

## Disabling negative contributors

Per-strategy metrics come from closed trades (`metrics_for_strategy`, dashboard / `live_gate_details`).

1. Run the report (paper recommended):

   ```bash
   cd server && source .venv/bin/activate
   python scripts/report_strategy_edge.py --paper
   ```

2. For strategies with **enough trades** and clearly **negative** total PnL on paper, turn the toggle **off** in the app or `POST /settings` with `strategies: { "standard": false, ... }`.
3. Re-run after a few weeks; correlation means “losers” can be regime-specific.

**Caution:** Auto-disabling in code without human review can strand you flat in a new regime. Prefer manual toggles informed by the report.

## Links

- [`paper-live-parity.md`](paper-live-parity.md)
- [`live-scale-rules.md`](live-scale-rules.md)
