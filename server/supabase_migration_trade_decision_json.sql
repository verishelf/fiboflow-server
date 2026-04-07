-- Optional: structured attribution JSON per fill (API returns as decision_json).
alter table public.trades
  add column if not exists decision_json jsonb;
