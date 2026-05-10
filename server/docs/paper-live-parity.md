# Paper vs live parity

Live fills, latency, and data feeds differ from paper. Before increasing **live** size, confirm the **same** configuration on paper produced acceptable behavior.

## Checklist

1. **Mode** — In Settings, `paper_or_live` matches what you think. Live requires `ALPACA_LIVE_KEY` / `ALPACA_LIVE_SECRET` in `server/.env`.
2. **Strategies** — Same toggles on Strategies / `POST /settings` `strategies` for paper test and live run (standard, Fibonacci, hybrid, AI scanner, strategy engine).
3. **Risk** — Same `risk_pct`, `MAX_ASSET_EXPOSURE_PCT`, `max_open_positions`, kill-switch env, and day-trading preset as you intend for live.
4. **Universe** — Same `SCAN_ASSETS`, penny mode, and AI asset selection so signals are comparable.
5. **Session** — US equities: entries respect regular session / filters you rely on; crypto trades 24/7.
6. **Persistence** — With Supabase, paper trades must be logging; otherwise dashboard metrics and `live_gate_details` are thin.

## Market data: IEX vs SIP

| Feed | Typical use | Notes |
|------|-------------|--------|
| `iex` (default) | Development, coarse equities | Free-tier friendly; may not match NBBO or tape you see elsewhere. |
| `sip` / `delayed_sip` | Serious US equity automation | Requires matching Alpaca **market data** subscription. |

Set `ALPACA_STOCK_FEED` in `server/.env`. Intraday signals and backtests can look different between IEX and SIP; treat paper vs live **under the same feed** when judging edge.

## After going live

- Compare **slippage** (`slippage_summary` / app analytics) and exit reasons vs paper.
- If behavior diverges, reduce size and return to paper until the cause is understood.

See also [`production-hardening.md`](production-hardening.md) and [`live-scale-rules.md`](live-scale-rules.md).
