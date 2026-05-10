-- Persist "Auto-close on scanner SELL" (POST /settings auto_sell_scanner_signal).
-- Run in Supabase SQL editor if trading_settings already exists without this column.

alter table public.trading_settings add column if not exists auto_sell_scanner_signal boolean default false;
