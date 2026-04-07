# Fiboflow — Expo + FastAPI Alpaca auto-trader

Mobile app (Expo Router + TypeScript) talks to a **Python FastAPI** backend that runs **MA+RSI**, **Fibonacci retracement**, and **hybrid AI** strategies against **Alpaca**, with **risk scaling**, **paper/live gating**, and optional **Supabase** logging.

**Security:** Keep all Alpaca and Supabase secrets in `server/.env` only (see `server/.env.example`). Never commit `.env`. If keys were shared in chat or elsewhere, **rotate them** in the Alpaca and Supabase dashboards.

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

**Symbols:** Default is **`BTC/USD`** (Alpaca crypto, trades ~24/7). Use **`SPY`**, **`AAPL`**, etc. for US stocks. Crypto pairs must include a slash (e.g. `ETH/USD`). The server picks stock vs crypto APIs automatically.

---

## Original Expo starter notes

This project began as an [Expo](https://expo.dev) app created with [`create-expo-app`](https://www.npmjs.com/package/create-expo-app).

### Get started (starter)

1. Install dependencies

   ```bash
   npm install
   ```

2. Start the app

   ```bash
   npx expo start
   ```

In the output, you'll find options to open the app in a

- [development build](https://docs.expo.dev/develop/development-builds/introduction/)
- [Android emulator](https://docs.expo.dev/workflow/android-studio-emulator/)
- [iOS simulator](https://docs.expo.dev/workflow/ios-simulator/)
- [Expo Go](https://expo.dev/go), a limited sandbox for trying out app development with Expo

You can start developing by editing the files inside the **app** directory. This project uses [file-based routing](https://docs.expo.dev/router/introduction).

## Get a fresh project

When you're ready, run:

```bash
npm run reset-project
```

This command will move the starter code to the **app-example** directory and create a blank **app** directory where you can start developing.

## Learn more

To learn more about developing your project with Expo, look at the following resources:

- [Expo documentation](https://docs.expo.dev/): Learn fundamentals, or go into advanced topics with our [guides](https://docs.expo.dev/guides).
- [Learn Expo tutorial](https://docs.expo.dev/tutorial/introduction/): Follow a step-by-step tutorial where you'll create a project that runs on Android, iOS, and the web.

## Join the community

Join our community of developers creating universal apps.

- [Expo on GitHub](https://github.com/expo/expo): View our open source platform and contribute.
- [Discord community](https://chat.expo.dev): Chat with Expo users and ask questions.
