# Fiboflow — Expo + FastAPI Alpaca auto-trader

Mobile app (Expo Router + TypeScript) talks to a **Python FastAPI** backend that runs **MA+RSI**, **Fibonacci retracement**, and **hybrid AI** strategies against **Alpaca**, with **risk scaling**, **paper/live gating**, and optional **Supabase** logging.

**Security:** Keep all Alpaca and Supabase secrets in `server/.env` only (see `server/.env.example`). Never commit `.env`. If keys were shared in chat or elsewhere, **rotate them** in the Alpaca and Supabase dashboards. For **HTTPS, rate limits, and optional `API_BEARER_TOKEN`**, see [`server/docs/production-hardening.md`](server/docs/production-hardening.md). When the server uses a bearer token, set **`EXPO_PUBLIC_API_BEARER_TOKEN`** in the project root `.env` (see root `.env.example`).

**Live money:** Paper/live parity, IEX vs SIP, kill-switch tuning, scaling rules, and Q-engine cadence are in [`server/docs/paper-live-parity.md`](server/docs/paper-live-parity.md), [`server/docs/risk-kill-switch-trailing.md`](server/docs/risk-kill-switch-trailing.md), [`server/docs/live-scale-rules.md`](server/docs/live-scale-rules.md), and [`server/docs/oos-strategy-culling.md`](server/docs/oos-strategy-culling.md).

## Backend (`server/`)

1. Create a virtualenv and install dependencies:

   ```bash
   cd server
   python3 -m venv .venv
   source .venv/bin/activate   # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```

2. Copy `server/.env.example` to `server/.env` and fill in **paper** (and optionally **live**) Alpaca keys, plus Supabase URL and service role key if you want DB persistence.

3. (Optional) In Supabase SQL editor, run `server/supabase_schema.sql` so `trades`, `performance_metrics`, and `trading_settings` exist. Without Supabase, the API still runs; persistence is skipped.

4. Run the API:

   ```bash
   cd server
   source .venv/bin/activate
   uvicorn main:app --reload --host 0.0.0.0 --port 8000
   ```

   **`--reload` restarts the process whenever files change** (normal for dev). For a **stable** process, omit `--reload`.

   **macOS — keep the API always running** (survives closing Terminal; restarts on crash): after `server/.venv` exists, from the repo root run `./scripts/install-macos-api-launchagent.sh`. Logs: `~/Library/Logs/fiboflow-api.log`. Stop: `launchctl bootout "gui/$(id -u)" ~/Library/LaunchAgents/com.fiboflow.api.plist`. Only one listener on port 8000 — quit manual `uvicorn` before installing.

Background auto-trading runs when **Auto trading** is ON in the app or via `POST /auto-trade-toggle`.

**Q-engine ML (optional):** Periodically retrain move-regressor / classifier on your `SCAN_ASSETS` and run the packaged backtest. See [`server/docs/qengine-ml-refresh.md`](server/docs/qengine-ml-refresh.md) and `server/scripts/refresh_qengine_ml.sh`.

## Frontend (Expo)

1. Install dependencies:

   ```bash
   npm install
   ```

2. **Backend must listen on all interfaces** (required for a real phone or emulator):

   ```bash
   uvicorn main:app --reload --host 0.0.0.0 --port 8000
   ```

   `127.0.0.1` only accepts connections on the same machine.

3. **Point the app at the machine that runs FastAPI.** On a **physical phone**, `http://127.0.0.1:8000` means “this phone”, not your computer — it will always fail.

   **Recommended:** copy `.env.example` to `.env` in the **project root** (not `server/`) and set your computer’s LAN address:

   ```bash
   # Example: Mac on Wi‑Fi — find IP with: ipconfig getifaddr en0
   EXPO_PUBLIC_API_URL=http://192.168.1.42:8000
   ```

   - **iOS Simulator** (same Mac): `http://127.0.0.1:8000` is usually fine.
   - **Android emulator**: `http://10.0.2.2:8000` (special alias to the host).
   - **Physical iPhone/Android + Expo Go**: phone and computer must be on the **same Wi‑Fi**; use `http://<your-computer-ip>:8000`.

   Restart Expo after changing `.env` (`npx expo start` — use `-c` to clear cache if the URL doesn’t update).

   Alternatively, set `expo.extra.apiUrl` in `app.json` to the same URL (no `.env`).

4. Start the app:

   ```bash
   npx expo start
   ```

Main UI: **Dashboard** (account + per-strategy performance), **Trades** (filters), **Settings** (auto trade, risk slider, strategies, live/paper with gate info).

## Web dashboard (Next.js)

A browser UI for the same FastAPI backend lives in [`website/`](website/).

1. `cd website && npm install`
2. Copy `website/env.example` to `website/.env.local` and set `NEXT_PUBLIC_API_URL` (and `NEXT_PUBLIC_API_BEARER_TOKEN` if the server uses `API_BEARER_TOKEN`).
3. `npm run dev` → open [http://localhost:3000](http://localhost:3000) while `uvicorn` runs on port 8000 (or your LAN URL).

**Symbols:** Default is **`BTC/USD`** (Alpaca crypto, trades ~24/7). Use **`SPY`**, **`AAPL`**, etc. for US stocks. Crypto pairs must include a slash (e.g. `ETH/USD`). The server picks stock vs crypto APIs automatically.

**What runs by default** (trading loop vs optional ML/scripts) is summarized in [`server/docs/runtime-and-optional-subsystems.md`](server/docs/runtime-and-optional-subsystems.md).

## Quality checks (local)

- **TypeScript:** `npm run typecheck` (same as `tsc --noEmit`)
- **Lint:** `npm run lint`
- **API tests:** from `server/`, `pip install -r requirements.txt` then `python -m pytest tests/ -q`

CI runs these on push/PR (see [`.github/workflows/ci.yml`](.github/workflows/ci.yml)).

## Expo starter / reset

Generic Expo and `create-expo-app` notes, plus the `reset-project` script, live in [`docs/expo-starter.md`](docs/expo-starter.md) so this README stays focused on Fiboflow.
