-- Optional: persist Alpaca key IDs and secrets from the app Settings screen (POST /settings).
-- Run in Supabase SQL editor after other trading_settings migrations.
-- Secrets are stored in plaintext; restrict DB access appropriately for your deployment.

alter table public.trading_settings
  add column if not exists alpaca_paper_key text,
  add column if not exists alpaca_paper_secret text,
  add column if not exists alpaca_live_key text,
  add column if not exists alpaca_live_secret text;
