-- Persist preference: auto-set default_symbol to highest-confidence AI scanner name each cycle.
alter table public.trading_settings
  add column if not exists auto_follow_ai_top_symbol boolean default true;

comment on column public.trading_settings.auto_follow_ai_top_symbol is
  'When true, server updates default_symbol to the scanner row with highest confidence each AI loop.';
