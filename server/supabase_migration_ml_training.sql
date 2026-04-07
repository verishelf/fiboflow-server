-- ML training audit table — run once in Supabase SQL editor.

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
create index if not exists ml_samples_user_labeled on public.ml_training_samples (user_id) where label is not null;
