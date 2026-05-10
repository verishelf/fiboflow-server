'use client';

import { useEffect, useState } from 'react';
import useSWR from 'swr';

import { Card, StatTile } from '@/components/ui/card';
import { ApiError, fiboflowApi } from '@/lib/api';
import { cn } from '@/lib/cn';
import type { PaperOrLive, SettingsPatch, StrategyToggles } from '@/lib/types';

export function SettingsView() {
  const { data: settings, error, mutate } = useSWR('settings-full', () => fiboflowApi.getSettings(), {
    refreshInterval: 15_000,
  });
  const [risk, setRisk] = useState(0.02);
  const [symbol, setSymbol] = useState('');
  const [strategies, setStrategies] = useState<StrategyToggles>({
    standard: true,
    fibonacci: true,
    hybrid: false,
    ai_scanner: true,
  });
  const [saving, setSaving] = useState(false);
  const [savingKeys, setSavingKeys] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [paperKey, setPaperKey] = useState('');
  const [paperSecret, setPaperSecret] = useState('');
  const [liveKey, setLiveKey] = useState('');
  const [liveSecret, setLiveSecret] = useState('');

  useEffect(() => {
    if (!settings) return;
    setRisk(settings.risk_pct);
    setSymbol(settings.default_symbol);
    setStrategies({ ...settings.strategies });
  }, [settings]);

  const apiError = error instanceof ApiError ? error : error ? String(error) : null;

  async function saveCore() {
    if (!settings) return;
    setSaving(true);
    setMsg(null);
    try {
      const patch: SettingsPatch = {
        risk_pct: risk,
        default_symbol: symbol.trim() || settings.default_symbol,
        strategies,
      };
      await fiboflowApi.patchSettings(patch);
      await mutate();
      setMsg('Saved');
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : 'Save failed');
    } finally {
      setSaving(false);
    }
  }

  async function saveKeys() {
    if (!settings) return;
    const patch: SettingsPatch = {};
    if (paperKey.trim()) patch.alpaca_paper_key = paperKey.trim();
    if (paperSecret.trim()) patch.alpaca_paper_secret = paperSecret.trim();
    if (liveKey.trim()) patch.alpaca_live_key = liveKey.trim();
    if (liveSecret.trim()) patch.alpaca_live_secret = liveSecret.trim();
    if (Object.keys(patch).length === 0) {
      setMsg('Enter at least one key or secret to update');
      return;
    }
    setSavingKeys(true);
    setMsg(null);
    try {
      await fiboflowApi.patchSettings(patch);
      await mutate();
      setPaperKey('');
      setPaperSecret('');
      setLiveKey('');
      setLiveSecret('');
      setMsg('API credentials saved on server');
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : 'Credential save failed');
    } finally {
      setSavingKeys(false);
    }
  }

  async function setMode(pol: PaperOrLive) {
    setSaving(true);
    setMsg(null);
    try {
      await fiboflowApi.patchSettings({ paper_or_live: pol });
      await mutate();
      setMsg(`Mode · ${pol}`);
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : 'Failed');
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-8">
      <div>
        <p className="text-sm font-medium text-accent">Configuration</p>
        <h2 className="mt-1 text-3xl font-semibold tracking-tight text-white">Settings</h2>
        <p className="mt-2 text-slate-400">POST changes to the same <code className="font-mono text-slate-300">/settings</code> route as the mobile app.</p>
      </div>

      {apiError ? (
        <div className="rounded-xl border border-loss/40 bg-loss/10 px-4 py-3 text-sm text-loss">
          {typeof apiError === 'string' ? apiError : apiError.message}
        </div>
      ) : null}

      {msg ? (
        <div
          className={cn(
            'rounded-xl px-4 py-3 text-sm',
            msg === 'Saved' ||
            msg.startsWith('Mode') ||
            msg.includes('credentials saved') ||
            msg.includes('API credentials')
              ? 'border border-profit/30 bg-profit/10 text-profit'
              : 'border border-amber-500/30 bg-amber-500/10 text-amber-200',
          )}>
          {msg}
        </div>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-3">
        <StatTile
          label="User id"
          value={settings?.user_id ? `${settings.user_id.slice(0, 8)}…` : '—'}
          sub="From API /settings"
        />
        <StatTile label="Live eligible" value={settings?.live_eligible ? 'Yes' : 'No'} sub="Alpaca live keys on server" />
        <StatTile
          label="Runtime ML"
          value={settings?.runtime_subsystems?.ml_enabled ? 'On' : 'Off'}
          sub="Env on FastAPI host"
        />
      </div>

      <Card title="Alpaca API keys" subtitle="Stored on your FastAPI host (and Supabase if trading_settings migration is applied). Never logged by this web app after submit.">
        <p className="mb-6 text-xs leading-relaxed text-slate-500">
          Paper keys drive paper trading; live keys unlock live mode when both key and secret are set. Leave a field empty to
          keep the current value on the server. Use HTTPS and a trusted network when sending secrets.
        </p>
        <div className="grid gap-8 md:grid-cols-2">
          <div className="space-y-4">
            <p className="text-xs font-semibold uppercase tracking-wider text-accent">Paper trading</p>
            <label className="block">
              <span className="text-xs text-slate-500">API key ID</span>
              <input
                type="password"
                autoComplete="off"
                value={paperKey}
                onChange={(e) => setPaperKey(e.target.value)}
                placeholder={settings?.paper_keys_configured ? '•••• leave blank to keep' : 'PK…'}
                className="mt-1 w-full rounded-xl border border-surface-border bg-surface-0 px-4 py-3 font-mono text-sm text-white placeholder:text-slate-600 focus:border-accent focus:outline-none focus:ring-1 focus:ring-accent"
              />
            </label>
            <label className="block">
              <span className="text-xs text-slate-500">Secret</span>
              <input
                type="password"
                autoComplete="off"
                value={paperSecret}
                onChange={(e) => setPaperSecret(e.target.value)}
                placeholder={settings?.paper_keys_configured ? '•••• leave blank to keep' : ''}
                className="mt-1 w-full rounded-xl border border-surface-border bg-surface-0 px-4 py-3 font-mono text-sm text-white placeholder:text-slate-600 focus:border-accent focus:outline-none focus:ring-1 focus:ring-accent"
              />
            </label>
          </div>
          <div className="space-y-4">
            <p className="text-xs font-semibold uppercase tracking-wider text-sky-400/90">Live trading</p>
            <label className="block">
              <span className="text-xs text-slate-500">API key ID</span>
              <input
                type="password"
                autoComplete="off"
                value={liveKey}
                onChange={(e) => setLiveKey(e.target.value)}
                placeholder={settings?.live_eligible ? '•••• leave blank to keep' : 'AK…'}
                className="mt-1 w-full rounded-xl border border-surface-border bg-surface-0 px-4 py-3 font-mono text-sm text-white placeholder:text-slate-600 focus:border-accent focus:outline-none focus:ring-1 focus:ring-accent"
              />
            </label>
            <label className="block">
              <span className="text-xs text-slate-500">Secret</span>
              <input
                type="password"
                autoComplete="off"
                value={liveSecret}
                onChange={(e) => setLiveSecret(e.target.value)}
                placeholder={settings?.live_eligible ? '•••• leave blank to keep' : ''}
                className="mt-1 w-full rounded-xl border border-surface-border bg-surface-0 px-4 py-3 font-mono text-sm text-white placeholder:text-slate-600 focus:border-accent focus:outline-none focus:ring-1 focus:ring-accent"
              />
            </label>
          </div>
        </div>
        <button
          type="button"
          onClick={() => void saveKeys()}
          disabled={savingKeys || !settings}
          className="mt-6 rounded-xl bg-sky-500/90 px-6 py-3 text-sm font-semibold text-white transition-opacity hover:opacity-90 disabled:opacity-40">
          {savingKeys ? 'Saving credentials…' : 'Save API credentials'}
        </button>
      </Card>

      <Card title="Broker mode" subtitle="Paper vs live (requires live keys on server)">
        <div className="flex flex-wrap gap-3">
          <ModeButton current={settings?.paper_or_live} value="paper" onSelect={() => void setMode('paper')} disabled={saving} />
          <ModeButton current={settings?.paper_or_live} value="live" onSelect={() => void setMode('live')} disabled={saving || !settings?.live_eligible} />
        </div>
        {!settings?.live_eligible ? (
          <p className="mt-3 text-xs text-slate-500">
            Live mode stays disabled until both live key and secret are saved (here or in server <code className="font-mono text-slate-400">.env</code>).
          </p>
        ) : null}
      </Card>

      <Card title="Risk & symbol" subtitle="Core loop parameters">
        <div className="grid gap-6 md:grid-cols-2">
          <label className="block">
            <span className="text-xs font-medium uppercase tracking-wider text-slate-500">Risk per trade (%)</span>
            <input
              type="number"
              step={0.5}
              min={0.5}
              max={20}
              value={Math.round(risk * 10_000) / 100}
              onChange={(e) => {
                const v = parseFloat(e.target.value);
                if (Number.isFinite(v)) setRisk(v / 100);
              }}
              className="mt-2 w-full rounded-xl border border-surface-border bg-surface-0 px-4 py-3 font-mono text-white ring-0 focus:border-accent focus:outline-none focus:ring-1 focus:ring-accent"
            />
          </label>
          <label className="block">
            <span className="text-xs font-medium uppercase tracking-wider text-slate-500">Default symbol</span>
            <input
              value={symbol}
              onChange={(e) => setSymbol(e.target.value)}
              placeholder="e.g. BTC/USD, AAPL"
              className="mt-2 w-full rounded-xl border border-surface-border bg-surface-0 px-4 py-3 font-mono text-white placeholder:text-slate-600 focus:border-accent focus:outline-none focus:ring-1 focus:ring-accent"
            />
          </label>
        </div>

        <div className="mt-6">
          <span className="text-xs font-medium uppercase tracking-wider text-slate-500">Strategies</span>
          <div className="mt-3 flex flex-wrap gap-3">
            {(Object.keys(strategies) as (keyof StrategyToggles)[]).map((key) => (
              <label key={key} className="flex cursor-pointer items-center gap-2 rounded-lg bg-surface-0 px-3 py-2 ring-1 ring-surface-border">
                <input
                  type="checkbox"
                  checked={strategies[key]}
                  onChange={(e) => setStrategies((s) => ({ ...s, [key]: e.target.checked }))}
                  className="h-4 w-4 rounded border-surface-border bg-surface-1 text-accent focus:ring-accent"
                />
                <span className="text-sm capitalize text-slate-300">{key.replace('_', ' ')}</span>
              </label>
            ))}
          </div>
        </div>

        <button
          type="button"
          onClick={() => void saveCore()}
          disabled={saving || !settings}
          className="mt-8 rounded-xl bg-accent px-6 py-3 text-sm font-semibold text-surface-0 transition-opacity hover:opacity-90 disabled:opacity-40">
          {saving ? 'Saving…' : 'Save changes'}
        </button>
      </Card>
    </div>
  );
}

function ModeButton({
  current,
  value,
  onSelect,
  disabled,
}: {
  current?: PaperOrLive;
  value: PaperOrLive;
  onSelect: () => void;
  disabled?: boolean;
}) {
  const active = current === value;
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onSelect}
      className={cn(
        'rounded-xl px-6 py-3 text-sm font-semibold uppercase tracking-wide ring-1 transition-all disabled:opacity-40',
        active ? 'bg-accent/20 text-accent ring-accent/50' : 'bg-surface-0 text-slate-400 ring-surface-border hover:text-white',
      )}>
      {value}
    </button>
  );
}
