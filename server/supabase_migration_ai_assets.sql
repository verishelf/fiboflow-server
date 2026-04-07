-- Run in Supabase SQL editor on an existing Fiboflow project.
-- Adds persisted AI asset picker state + last-ranked snapshot rows.

alter table public.trading_settings
  add column if not exists ai_asset_selection jsonb default '{}'::jsonb;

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
