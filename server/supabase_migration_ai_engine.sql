-- Run once in Supabase SQL editor on existing Fiboflow DBs (additive migration).

alter table public.trades
  add column if not exists confidence numeric,
  add column if not exists asset_score numeric,
  add column if not exists regime text,
  add column if not exists session text,
  add column if not exists risk_used numeric;

create index if not exists trades_user_strategy_ai on public.trades (user_id, strategy)
  where strategy = 'AI_SCANNER';

-- Optional aggregate table for dashboard / reporting (server may still use performance_metrics).
create table if not exists public.strategy_performance (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.users (id) on delete cascade,
  strategy text not null,
  win_rate numeric,
  pnl numeric,
  trades_count int default 0,
  updated_at timestamptz default now(),
  unique (user_id, strategy)
);

create index if not exists strategy_perf_user on public.strategy_performance (user_id);
