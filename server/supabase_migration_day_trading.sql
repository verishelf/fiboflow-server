-- Day vs swing trading intent (nullable = never applied presets; env defaults unchanged).
alter table public.trading_settings
  add column if not exists day_trading boolean;

comment on column public.trading_settings.day_trading is
  'When true/false, server applies day-trading vs swing risk presets. NULL = unset (use env defaults only).';
