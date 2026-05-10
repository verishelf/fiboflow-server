# Production hardening (beyond LAN development)

The default **Fiboflow** setup assumes a **trusted local network**: the Expo app on your phone talks to **HTTP** on your computer’s IP. The API has **no built-in end-user auth** in that mode. Before exposing the stack to the **public internet** or a **shared host**, you should address the items below.

## TLS (HTTPS)

- Terminate TLS at a **reverse proxy** (Caddy, nginx, Cloudflare, AWS ALB) in front of `uvicorn`, or run the app behind a **VPN** or **Tailscale** so traffic never hits the open internet in cleartext.
- Do not ship a raw `http://0.0.0.0:8000` service on a public interface.

## Authentication

- This repo supports an optional **shared API secret** (`API_BEARER_TOKEN`) and/or **Supabase Auth JWT** verification (`SUPABASE_JWT_SECRET`). When either is set, requests must send `Authorization: Bearer <token>`; `/health`, `/docs`, `/openapi.json`, and `/redoc` stay open.
- `FiboflowSecurityMiddleware` accepts the static secret (maps unauthenticated device access to `DEFAULT_USER_ID`) or a valid Supabase user JWT (`sub` claim identifies the user for future per-user features).
- For anything multi-user or high-stakes, use **HTTPS**, JWTs from Supabase (or another OIDC provider), and per-user secrets — not a single shared device token only.

## Encrypted Alpaca credentials (optional)

- When `FIBOFLOW_CREDENTIALS_FERNET_KEY` is set to a **Fernet** key (`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`), persisted Alpaca keys are stored in `trading_settings.alpaca_credentials_enc` and plaintext columns are cleared on write. Without the key, behavior matches legacy plaintext columns.

## Rate limiting (optional)

- Set `API_RATE_LIMIT_PER_MINUTE` to a positive integer to enable an **in-process** per-IP limit (suitable for a single `uvicorn` worker). For multi-instance deployments, enforce limits at the **edge** (see below) instead of or in addition to this.

## Secrets and rotation

- **Alpaca** and **Supabase** keys must live only in `server/.env` (or your host’s secret store). If a key is ever committed, shared in chat, or logged, **rotate** it in the Alpaca/Supabase dashboards and update the env.
- The root [`README.md`](../../README.md) calls out the same; treat API tokens like passwords.

## Process isolation

- Run **one** `uvicorn` (or gunicorn workers) with **resource limits** appropriate to your host; the trading loop is **CPU- and I/O-heavy**; avoid co-hosting with untrusted tenants on the same account without a container boundary.

## Optional subsystems and ML

- See [`runtime-and-optional-subsystems.md`](runtime-and-optional-subsystems.md) for what is always on vs batch scripts; disable heavy jobs you do not need in production to reduce load and third-party API usage.

## Stable API process (live trading)

- **Do not use `--reload`** for the process that owns real orders: file watchers restart mid-loop and can duplicate or miss broker state reconciliation.
- **Single worker:** run one `uvicorn` process (default). Multiple workers duplicate the in-memory `trading_loop`.
- **macOS:** install the LaunchAgent from [`../../scripts/install-macos-api-launchagent.sh`](../../scripts/install-macos-api-launchagent.sh) so the API survives Terminal closes and restarts on crash. Logs: `~/Library/Logs/fiboflow-api.log`.
- **Typical production command** (from `server/`, venv active):

  ```bash
  python -m uvicorn main:app --host 0.0.0.0 --port 8000
  ```

## Client bearer token (Expo)

- When `API_BEARER_TOKEN` is set on the server, configure the app with the same secret via **`EXPO_PUBLIC_API_BEARER_TOKEN`** in the project root `.env` (see root [`.env.example`](../../.env.example)). Restart Metro after changes.

## Production checklist (real money)

1. Live Alpaca keys only in `server/.env`; keys rotated if ever exposed.
2. HTTPS or VPN/Tailscale in front of the API if it leaves your LAN; never expose plain HTTP publicly.
3. Non-empty `API_BEARER_TOKEN` and/or `SUPABASE_JWT_SECRET` if the API is reachable by anyone other than you.
4. Optional: `FIBOFLOW_CREDENTIALS_FERNET_KEY` so stored Alpaca keys are not plaintext in Postgres.
5. Optional: `API_RATE_LIMIT_PER_MINUTE` and/or edge rate limits / WAF.
6. Stable `uvicorn` without `--reload`; one process.
7. Paper trade with the **same** strategies, symbols, and risk as live before sizing up (see [`paper-live-parity.md`](paper-live-parity.md)).
8. Review kill-switch and position-hold settings for your account size (see [`risk-kill-switch-trailing.md`](risk-kill-switch-trailing.md)).
