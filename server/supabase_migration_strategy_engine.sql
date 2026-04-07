-- Strategy Engine: modular day-trading toggles, risk, and evaluation snapshot (JSON).
alter table public.trading_settings
  add column if not exists strategy_engine jsonb default '{}'::jsonb;
