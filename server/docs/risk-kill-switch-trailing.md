# Risk, kill switch, and trailing exits

Tuning these for **your account size** and **holding horizon** protects long-run PnL more than adding strategies.

## Kill switch (`server/.env`)

Handled in [`../kill_switch.py`](../kill_switch.py) and invoked from the AI scanner path ([`../ai_cycle.py`](../ai_cycle.py)):

| Variable | Role |
|----------|------|
| `KILL_SWITCH_MAX_DAILY_DD` | Halt new risk if equity vs **start-of-day** drops by this fraction (e.g. `0.25` = 25%). |
| `KILL_SWITCH_MAX_LOSS_STREAK` | Halt after this many **consecutive losing SELL** closes (recent history). |
| `KILL_SWITCH_SKIP_DAILY_DD_UNDER_USD` | Below this equity level, **skip** the daily % drawdown rule so micro accounts are not stopped by noise. |

**Micro balances:** Defaults already skew looser on daily % DD for small accounts. If you still trip often, raise `KILL_SWITCH_SKIP_DAILY_DD_UNDER_USD` or widen `KILL_SWITCH_MAX_DAILY_DD` slightly—then validate on paper.

**Larger live accounts:** Tighten daily DD and streak limits so one bad day cannot erase weeks of gains.

Runtime mirrors of the first three appear under **Settings → Risk controls** (`POST /settings` `risk_controls`) for quick adjustment without editing `.env`.

## Position hold timer

`MAX_POSITION_HOLD_SEC` (default 28800 ≈ 8 hours) caps how long a long can stay open before the trailing loop may force-flat. Align with your style:

- **Day trading preset** — Shorter holds via [`../day_trading_presets.py`](../day_trading_presets.py).
- **Swing** — Larger hold cap or `0` to disable forced time exit (verify trailing-stop behavior still matches your plan).

## Trailing stops

Trailing state is updated in the scanner cycle (`_bootstrap_trailing_for_open_longs`, `_process_trailing_exits`). If exits feel too tight or too loose, review [`../trailing_stop.py`](../trailing_stop.py) and your symbol volatility—not only entry logic.

## Order of operations

Kill switch and news/session filters run **before** new entries; trailing processing can still exit existing positions. Ensure you understand that halting **new** risk does not always mean flat instantly.
