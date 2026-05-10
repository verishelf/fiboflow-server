# Rules for scaling live size

These are **discipline guidelines**, not guarantees. The API exposes an advisory snapshot as `live_scale_advisory` on **GET /settings** (see [`../performance.py`](../performance.py) `paper_scale_readiness`).

## Suggested policy

1. **Prove on paper first** — Same strategies, symbols, and risk as you plan for live ([`paper-live-parity.md`](paper-live-parity.md)).
2. **Minimum sample** — Do not increase `risk_pct` or capital until you have enough **closed** paper outcomes; noisy short windows lie.
3. **Risk-adjusted sanity** — Prefer stable win rate and bounded rolling drawdown on recent paper PnL before scaling.
4. **One lever at a time** — Change either capital, `risk_pct`, or universe—not all three in the same week.
5. **Q-engine / models** — After retraining or changing `SCAN_ASSETS`, run [`qengine-ml-refresh.md`](qengine-ml-refresh.md) workflow and re-paper-trade.

## Configuring the advisory thresholds

In `server/.env`:

| Variable | Default | Meaning |
|----------|---------|---------|
| `LIVE_SCALE_MIN_PAPER_TRADES` | 30 | Minimum closed PnL rows in the lookback window. |
| `LIVE_SCALE_MIN_WIN_RATE` | 0.52 | Minimum win rate over those rows. |
| `LIVE_SCALE_MAX_ROLLING_DRAWDOWN` | 0.12 | Max rolling drawdown on the cumulative PnL series (same window). |
| `LIVE_SCALE_LOOKBACK_TRADES` | 120 | Max recent paper rows pulled for the calculation. |

The app **Settings** screen shows pass/fail for each check. Failing checks do **not** block live mode; they are reminders only.

## When checks pass

Consider a **small** live step-up, then monitor slippage, kill-switch trips, and attribution before the next increase.

## When checks fail

Stay on paper or **reduce** live risk until metrics recover, or fix the strategy mix ([`oos-strategy-culling.md`](oos-strategy-culling.md)).
