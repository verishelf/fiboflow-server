-- Persistent trading-loop samples (GET /trader/activity/history).
-- Run in Supabase SQL editor if this table is not present yet.
-- RLS: enable as needed; server uses service_role and bypasses RLS by default.

create table if not exists public.trader_activity_events (
  id uuid primary key default gen_random_uuid(),
  user_id text not null,
  paper_or_live text not null check (paper_or_live in ('paper', 'live')),
  payload jsonb not null,
  created_at timestamptz not null default now()
);

create index if not exists trader_activity_events_user_mode_created_idx
  on public.trader_activity_events (user_id, paper_or_live, created_at desc);
