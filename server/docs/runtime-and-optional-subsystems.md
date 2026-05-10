# Default runtime vs optional subsystems

This document maps **what runs in the long-lived API process** (`uvicorn main:app`) vs **what is optional scripts / cron / manual steps**.

## Always on (core process)

When you start the FastAPI app:

| Subsystem | Role |
|----------|------|
| **Lifespan + `trading_loop`** | Main background task: market checks, strategy evaluation, order routing when **Auto trading** is enabled. |
| **`_penny_scheduler_loop`** | Wakes on an interval; may run scheduled penny watchlist work when configured. |
| **Broker + settings** | Reads env (`server/.env`); paper and optional live Alpaca clients. |
| **In-process `AppState`** | Auto-trade flag, risk %, strategy toggles, AI asset selection, trailing stops, activity log, etc. |

Without **Supabase** credentials, the API still runs: DB persistence is skipped; settings may be env-only or file-backed depending on the rest of the code paths.

**Auto trading** is not “always placing orders” — it is active only when the client sets auto-trade on (e.g. `POST /auto-trade-toggle`) and the loop allows entries (hours, risk, kill switch, etc.).

## Optional / conditional inside the same process

| Subsystem | When it runs |
|----------|----------------|
| **ML retrain loop** | Started only if `ml_enabled` (or equivalent settings flag) is true in your env/settings. |
| **Q-engine / move regressor** | Used when Q-engine and model flags are on; see [`qengine-ml-refresh.md`](qengine-ml-refresh.md). |
| **AI learning cycle** | When AI learning is enabled in settings; hydrates or updates runtime nudges. |

## Not part of the default HTTP process

These are **scripts or shell jobs** you run separately when needed:

| Item | Location / notes |
|------|------------------|
| Q-engine ML retrain + backtest | `server/scripts/refresh_qengine_ml.sh`, `server/scripts/train_qengine_models.py`, `server/scripts/backtest_qengine.py` — see [`qengine-ml-refresh.md`](qengine-ml-refresh.md), optional [`com.fiboflow.qengine.refresh.plist`](../scripts/com.fiboflow.qengine.refresh.plist) |
| Live / paper discipline | [`paper-live-parity.md`](paper-live-parity.md), [`risk-kill-switch-trailing.md`](risk-kill-switch-trailing.md), [`live-scale-rules.md`](live-scale-rules.md), [`oos-strategy-culling.md`](oos-strategy-culling.md) |
| ML label backfill | `server/scripts/backfill_ml_labels.py` |
| Universe rebuild | `server/scripts/rebuild_universe.py` |
| Q-engine / strategy backtests | Packaged backtest code under `server/qengine/backtesting/` and `server/strategy_engine/backtest.py` — which entry is “authoritative” depends on your workflow; prefer one path per use case. |

## Client app

The **Expo** app is a **thin client** over this API. It does not run strategies locally. Point it at the machine running the API with `EXPO_PUBLIC_API_URL` (see root `README.md`).
