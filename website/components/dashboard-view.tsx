'use client';

import useSWR from 'swr';

import { DashboardCharts } from '@/components/dashboard-charts';
import { Card, StatTile } from '@/components/ui/card';
import { ApiError, fiboflowApi } from '@/lib/api';
import { cn } from '@/lib/cn';

const pollMs = 8_000;

export function DashboardView() {
  const { data: account, error: accountErr } = useSWR('dashboard-account', () => fiboflowApi.getAccount(), {
    refreshInterval: pollMs,
  });
  const { data: settings, mutate: mutSettings } = useSWR(
    'dashboard-settings',
    () => fiboflowApi.getSettings(),
    { refreshInterval: pollMs },
  );
  const { data: trader } = useSWR('dashboard-trader', () => fiboflowApi.getTraderStatus(), {
    refreshInterval: pollMs,
  });
  const { data: positions } = useSWR('dashboard-positions', () => fiboflowApi.getPositions(), {
    refreshInterval: pollMs,
  });
  const { data: insights } = useSWR('dashboard-insights', () => fiboflowApi.getPerformanceInsights(), {
    refreshInterval: 30_000,
  });
  const { data: activity } = useSWR('dashboard-activity', () => fiboflowApi.getTraderActivity(), {
    refreshInterval: pollMs,
  });

  const apiError = accountErr instanceof ApiError ? accountErr : accountErr ? String(accountErr) : null;

  async function onAutoTrade(next: boolean) {
    try {
      await fiboflowApi.setAutoTrade({ enabled: next });
      void mutSettings();
    } catch (e) {
      alert(e instanceof ApiError ? e.message : 'Toggle failed');
    }
  }

  async function onLive(next: boolean) {
    try {
      await fiboflowApi.setLiveMode({ enabled: next });
      void mutSettings();
    } catch (e) {
      alert(e instanceof ApiError ? e.message : 'Live toggle failed');
    }
  }

  const equity = account?.equity ?? '—';
  const mode = settings?.paper_or_live?.toUpperCase() ?? '—';
  const positionCount =
    positions?.filter((p) => {
      const q = parseFloat(String(p.qty ?? '0'));
      return Number.isFinite(q) && Math.abs(q) > 1e-9;
    }).length ?? 0;

  return (
    <div className="space-y-8">
      {apiError ? (
        <div className="rounded-xl border border-loss/40 bg-loss/10 px-4 py-3 text-sm text-loss">
          <strong className="font-semibold">Cannot reach API.</strong> Check{' '}
          <code className="rounded bg-surface-0 px-1.5 py-0.5 font-mono text-xs">NEXT_PUBLIC_API_URL</code> and
          that FastAPI is running. {typeof apiError === 'string' ? apiError : apiError.message}
        </div>
      ) : null}

      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <p className="text-sm font-medium text-accent">Live overview</p>
          <h2 className="mt-1 text-3xl font-semibold tracking-tight text-white">Command center</h2>
          <p className="mt-2 max-w-2xl text-slate-400">
            Same backend as the Expo app — account, loop state, positions, and execution quality at a glance.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <ToggleChip
            label="Auto-trade"
            active={settings?.auto_trade === true}
            onChange={onAutoTrade}
            disabled={!settings}
          />
          <ToggleChip label="Live mode" active={settings?.paper_or_live === 'live'} onChange={onLive} disabled={!settings} />
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatTile label="Equity" value={`$${equity}`} sub={account?.status ? `Status · ${account.status}` : undefined} />
        <StatTile
          label="Buying power"
          value={`$${account?.buying_power ?? '—'}`}
          sub={`Broker mode · ${mode}`}
        />
        <StatTile
          label="Default symbol"
          value={settings?.default_symbol ?? '—'}
          sub={trader?.symbol && trader.symbol !== settings?.default_symbol ? `Loop: ${trader.symbol}` : 'Scanner symbol'}
        />
        <StatTile
          label="Open positions"
          value={String(positionCount)}
          sub={positions?.length != null ? `${positions.length} rows from broker` : undefined}
        />
      </div>

      <DashboardCharts liveEquity={account?.equity} />

      <div className="grid gap-6 lg:grid-cols-2">
        <Card
          title="Trading loop"
          subtitle="Latest snapshot from the server polling cycle">
          <dl className="grid gap-3 text-sm">
            <Row k="Signal" v={trader?.signal ?? '—'} />
            <Row k="Strategy" v={trader?.strategy_profile ?? '—'} />
            <Row k="Order mode" v={trader?.order_mode?.toUpperCase() ?? '—'} />
            <Row k="Bars" v={trader?.bars != null ? String(trader.bars) : '—'} />
            <Row k="Position qty" v={trader?.position_qty != null ? String(trader.position_qty) : '—'} />
            <Row k="Last check" v={trader?.last_check_at ? formatTime(trader.last_check_at) : '—'} />
          </dl>
          {trader?.note ? (
            <p className="mt-4 rounded-lg bg-surface-0/80 px-3 py-2 text-xs text-slate-400 ring-1 ring-surface-border">
              {trader.note}
            </p>
          ) : null}
        </Card>

        <Card title="Trading insights" subtitle="Edge, parity, regime — GET /performance/insights">
          {insights ? (
            <div className="space-y-3 text-sm">
              <p>
                <span className="text-slate-500">Regime</span>{' '}
                <span className="font-medium text-white">
                  {String(insights.regime.regime)} · {String(insights.regime.symbol ?? '')}
                </span>
              </p>
              <p>
                <span className="text-slate-500">Parity</span>{' '}
                <span className={insights.paper_live_parity.all_checks_pass ? 'text-profit' : 'text-amber-400'}>
                  {insights.paper_live_parity.all_checks_pass ? 'Checks passing' : 'Needs attention'}
                </span>
                <span className="text-slate-500"> · feed {insights.paper_live_parity.alpaca_stock_feed}</span>
              </p>
              <p>
                <span className="text-slate-500">Slippage ({insights.slippage.window_days}d)</span>{' '}
                <span className="font-mono text-slate-300">
                  {insights.slippage.avg_slippage_bps > 0 ? '+' : ''}
                  {insights.slippage.avg_slippage_bps.toFixed(1)} bps avg · {insights.slippage.trades_with_fill} fills
                </span>
              </p>
            </div>
          ) : (
            <p className="text-sm text-slate-500">Loading insights…</p>
          )}
        </Card>
      </div>

      <Card title="Open positions" subtitle="From Alpaca via GET /positions">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[520px] text-left text-sm">
            <thead>
              <tr className="border-b border-surface-border text-xs uppercase tracking-wider text-slate-500">
                <th className="pb-3 font-medium">Symbol</th>
                <th className="pb-3 font-medium">Qty</th>
                <th className="pb-3 font-medium">Avg entry</th>
                <th className="pb-3 font-medium">Market value</th>
                <th className="pb-3 font-medium text-right">Unrealized</th>
              </tr>
            </thead>
            <tbody>
              {!positions?.length ? (
                <tr>
                  <td colSpan={5} className="py-8 text-center text-slate-500">
                    No open positions
                  </td>
                </tr>
              ) : (
                positions.map((p) => {
                  const upl = parseFloat(p.unrealized_pl);
                  const tone = Number.isFinite(upl) ? (upl >= 0 ? 'profit' : 'loss') : 'neutral';
                  return (
                    <tr key={p.symbol} className="border-b border-surface-border/60 last:border-0">
                      <td className="py-3 font-mono font-medium text-white">{p.symbol}</td>
                      <td className="py-3 font-mono text-slate-300">{p.qty}</td>
                      <td className="py-3 font-mono text-slate-400">${p.avg_entry_price}</td>
                      <td className="py-3 font-mono text-slate-300">${p.market_value}</td>
                      <td className={cn('py-3 text-right font-mono', tone === 'profit' ? 'text-profit' : tone === 'loss' ? 'text-loss' : 'text-slate-400')}>
                        ${p.unrealized_pl}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="Activity stream" subtitle="Recent samples from GET /trader/activity">
        <ul className="max-h-72 space-y-2 overflow-y-auto pr-1 text-xs font-mono text-slate-400">
          {(activity?.events ?? []).slice(0, 24).map((ev, i) => (
            <li key={i} className="rounded-lg bg-surface-0/60 px-3 py-2 ring-1 ring-surface-border/50">
              <span className="text-slate-500">{ev.t ? formatTime(ev.t) : '—'}</span>{' '}
              <span className="text-accent">{ev.symbol ?? '—'}</span> · {ev.signal ?? '—'} ·{' '}
              {ev.note ?? ''}
            </li>
          ))}
          {!activity?.events?.length ? <li className="text-slate-500">No events yet.</li> : null}
        </ul>
      </Card>
    </div>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between gap-4 border-b border-surface-border/40 py-2 last:border-0">
      <dt className="text-slate-500">{k}</dt>
      <dd className="text-right font-mono text-slate-200">{v}</dd>
    </div>
  );
}

function ToggleChip({
  label,
  active,
  onChange,
  disabled,
}: {
  label: string;
  active: boolean;
  onChange: (v: boolean) => void | Promise<void>;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={() => void onChange(!active)}
      className={cn(
        'rounded-full px-4 py-2 text-sm font-medium transition-all ring-1 disabled:opacity-40',
        active
          ? 'bg-accent/20 text-accent ring-accent/40 shadow-[0_0_20px_-4px_var(--accent)]'
          : 'bg-surface-1 text-slate-400 ring-surface-border hover:text-white',
      )}>
      {label}: {active ? 'On' : 'Off'}
    </button>
  );
}

function formatTime(iso: string) {
  try {
    const d = new Date(iso);
    return d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
  } catch {
    return iso;
  }
}
