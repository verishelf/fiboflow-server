-- Encrypted Alpaca blob column on trading_settings. Run after supabase_schema.sql.
-- (Stripe / subscriptions removed from the app; drop legacy table in Supabase if desired:
--   drop table if exists public.subscriptions;)

alter table public.trading_settings
  add column if not exists alpaca_credentials_enc text;

comment on column public.trading_settings.alpaca_credentials_enc is 'Fernet blob for the four Alpaca key fields when FIBOFLOW_CREDENTIALS_FERNET_KEY is set on the API.';
