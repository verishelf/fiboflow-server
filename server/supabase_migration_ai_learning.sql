-- AI learning layer: per-user toggle + stored OpenAI suggestions (run in Supabase SQL editor).

alter table public.trading_settings
  add column if not exists ai_learning_enabled boolean default false;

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
