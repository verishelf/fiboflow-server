-- Optional: merge ai_scanner into existing trading_settings.strategies JSONB (defaults true if missing).
update public.trading_settings
set strategies = coalesce(strategies, '{}'::jsonb) || '{"ai_scanner": true}'::jsonb
where not coalesce(strategies, '{}'::jsonb) ? 'ai_scanner';
