-- Run in Supabase SQL editor. Creates tables for Fiboflow.

create extension if not exists "pgcrypto";

create table if not exists public.users (
  id uuid primary key default gen_random_uuid(),
  email text,
  created_at timestamptz default now()
);

create table if not exists public.trades (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.users (id) on delete cascade,
  strategy text not null,
  paper_or_live text not null check (paper_or_live in ('paper', 'live')),
  side text not null,
  symbol text not null,
  qty numeric,
  price numeric,
  pnl numeric,
  status text,
  external_id text,
  confidence numeric,
  asset_score numeric,
  regime text,
  session text,
  risk_used numeric,
  decision_json jsonb,
  created_at timestamptz default now()
);

create index if not exists trades_user_strategy on public.trades (user_id, strategy);
create index if not exists trades_user_mode on public.trades (user_id, paper_or_live);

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

create table if not exists public.ml_training_samples (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.users (id) on delete cascade,
  symbol text not null,
  paper_or_live text not null check (paper_or_live in ('paper', 'live')),
  features jsonb not null default '{}'::jsonb,
  label int,
  horizon int not null default 3,
  meta jsonb not null default '{}'::jsonb,
  created_at timestamptz default now()
);

create index if not exists ml_samples_user_created on public.ml_training_samples (user_id, created_at desc);

create table if not exists public.performance_metrics (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.users (id) on delete cascade,
  strategy text not null,
  win_rate numeric,
  drawdown numeric,
  total_pnl numeric,
  trades_count int default 0,
  updated_at timestamptz default now(),
  unique (user_id, strategy)
);

create table if not exists public.trading_settings (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null unique references public.users (id) on delete cascade,
  auto_trade boolean default true,
  risk_pct numeric default 0.01,
  strategies jsonb default '{"standard": true, "fibonacci": true, "hybrid": false, "ai_scanner": true}'::jsonb,
  paper_or_live text default 'paper' check (paper_or_live in ('paper', 'live')),
  default_symbol text default 'BTC/USD',
  auto_follow_ai_top_symbol boolean default true,
  ai_asset_selection jsonb default '{}'::jsonb,
  ai_learning_enabled boolean default false,
  updated_at timestamptz default now()
);

create table if not exists public.asset_ai_snapshots (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.users (id) on delete cascade,
  symbol text not null,
  paper_or_live text not null check (paper_or_live in ('paper', 'live')),
  score numeric,
  confidence numeric,
  signal text,
  regime text,
  ai_selected boolean default false,
  updated_at timestamptz default now(),
  unique (user_id, symbol, paper_or_live)
);

create index if not exists asset_ai_snapshots_user_mode on public.asset_ai_snapshots (user_id, paper_or_live);

create table if not exists public.ai_learning_suggestions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.users (id) on delete cascade,
  created_at timestamptz default now(),
  strategy_win_rates jsonb not null default '{}'::jsonb,
  scoring_adjustments jsonb not null default '{}'::jsonb,
  recommended_position_size jsonb not null default '{}'::jsonb,
  market_conditions jsonb not null default '{}'::jsonb
);

create index if not exists ai_learning_suggestions_user_created
  on public.ai_learning_suggestions (user_id, created_at desc);

-- Seed default user matching config DEFAULT_USER_ID (optional).
insert into public.users (id, email)
values ('00000000-0000-0000-0000-000000000001', 'default@local')
on conflict (id) do nothing;

alter table public.trading_settings
  add column if not exists alpaca_credentials_enc text;

alter table public.trading_settings
  add column if not exists auto_sell_scanner_signal boolean default false;
